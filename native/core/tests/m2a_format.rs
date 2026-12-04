use mib_core::{SCHEMA_VERSION, open_memory};
use rusqlite::Connection;
use std::fs;
use std::path::PathBuf;

#[test]
fn opens_the_current_schema_with_sqlcipher_and_fts5() {
    let path = PathBuf::from(format!(
        "/tmp/mib-rust-schema-{}.sqlite3",
        std::process::id()
    ));
    let key = [b'k'; 32];
    let db = open_memory(&path, &key).unwrap();
    assert_eq!(
        db.pragma_query_value(None, "user_version", |row| row.get::<_, u32>(0))
            .unwrap(),
        SCHEMA_VERSION
    );
    let cipher = db
        .pragma_query_value(None, "cipher_version", |row| row.get::<_, String>(0))
        .unwrap();
    assert!(cipher.starts_with("4."));
    db.execute(
        "INSERT INTO pages(url,title,body,page_key) VALUES (?1,?2,?3,?1)",
        ("https://fixture.test/reading", "임대차 안내", "합성 본문"),
    )
    .unwrap();
    let matches: u32 = db
        .query_row(
            "SELECT count(*) FROM pages_fts WHERE pages_fts MATCH ?1",
            [r#""임대차"*"#],
            |r| r.get(0),
        )
        .unwrap();
    assert_eq!(matches, 1);
    db.close().unwrap();

    let undecoded = Connection::open(&path).unwrap();
    assert!(
        undecoded
            .query_row("SELECT title FROM pages", [], |r| r.get::<_, String>(0))
            .is_err()
    );
    undecoded.close().unwrap();
    assert!(open_memory(&path, &[b'x'; 32]).is_err());
    let db = open_memory(&path, &key).unwrap();
    assert_eq!(
        db.query_row("SELECT body FROM pages", [], |r| r.get::<_, String>(0))
            .unwrap(),
        "합성 본문"
    );
    db.close().unwrap();
    fs::remove_file(path).unwrap();
}

#[test]
fn reads_the_encrypted_python_release_fixture_if_supplied() {
    let Some(original) = std::env::var_os("MIB_PARITY_DB") else {
        return;
    };
    let copy = PathBuf::from(format!(
        "/tmp/mib-rust-python-parity-{}.sqlite3",
        std::process::id()
    ));
    fs::copy(original, &copy).unwrap();
    let db = open_memory(&copy, &[b's'; 32]).unwrap();
    let saved: u32 = db
        .query_row("SELECT count(*) FROM pages", [], |r| r.get(0))
        .unwrap();
    let vectors: u32 = db
        .query_row(
            "SELECT count(*) FROM pages WHERE length(embedding)=1024",
            [],
            |r| r.get(0),
        )
        .unwrap();
    assert_eq!(saved, 299);
    assert_eq!(vectors, saved);
    assert_eq!(
        db.query_row("SELECT count(*) FROM profiles", [], |r| r.get::<_, u32>(0))
            .unwrap(),
        2
    );
    db.close().unwrap();
    fs::remove_file(copy).unwrap();
}
