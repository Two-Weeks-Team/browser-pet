use mib_core::capture::Observation;
use mib_core::store::{DIMENSIONS, MemoryStore};
use std::path::PathBuf;

#[test]
fn one_rust_store_saves_reopens_and_deletes_canonical_readings() {
    let home = PathBuf::from(format!("/tmp/mib-rust-reading-{}", std::process::id()));
    std::fs::create_dir(&home).unwrap();
    let path = home.join("memory.sqlite3");
    let key = [b'p'; 32];
    let original = "https://fixture.test/read/";
    let id = {
        let mut store = MemoryStore::open(&path, key).unwrap();
        let id = store
            .save(
                original,
                "임대차",
                "합성 안내",
                "a",
                &Observation::default(),
            )
            .unwrap()
            .unwrap();
        assert_eq!(
            store
                .save(
                    &format!("{original}?utm_source=b"),
                    "임대차",
                    "합성 안내",
                    "b",
                    &Observation::default(),
                )
                .unwrap(),
            Some(id),
        );
        let mut encoded = vec![0; DIMENSIONS * 4];
        encoded[..4].copy_from_slice(&1f32.to_le_bytes());
        store
            .connection()
            .execute("UPDATE pages SET embedding=?1 WHERE id=?2", (encoded, id))
            .unwrap();
        id
    };

    let mut store = MemoryStore::open(&path, key).unwrap();
    let keyword = store.keywords("임대차").unwrap();
    assert_eq!(keyword.len(), 1);
    assert_eq!((keyword[0].id, keyword[0].url.as_str()), (id, original));
    let mut vector = [0f32; DIMENSIONS];
    vector[0] = 1.0;
    assert_eq!(store.meaning(&vector).unwrap(), keyword);
    assert!(store.delete(id, original).unwrap());
    assert!(!store.delete(id, original).unwrap());
    drop(store);

    let reopened = MemoryStore::open(&path, key).unwrap();
    assert!(reopened.keywords("임대차").unwrap().is_empty());
    assert!(reopened.meaning(&vector).unwrap().is_empty());
    drop(reopened);
    std::fs::remove_dir_all(home).unwrap();
}
