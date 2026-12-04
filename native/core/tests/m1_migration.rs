use mib_core::open_memory;
use rusqlite::Connection;

#[test]
fn imports_m1_profiles_and_log_once_without_changing_the_legacy_file() {
    let home = std::env::temp_dir().join(format!("mib-m1-migration-{}", std::process::id()));
    std::fs::create_dir(&home).unwrap();
    let legacy = home.join("memex-in-browser.sqlite3");
    let current = home.join("memory.sqlite3");
    {
        let db = Connection::open(&legacy).unwrap();
        db.execute_batch(
            "CREATE TABLE profiles(profile_id TEXT, name TEXT, device_id TEXT, first_seen TEXT, last_seen TEXT);
             CREATE TABLE utterance_log(id INTEGER, ts TEXT, device_id TEXT, profile_id TEXT, page_key TEXT,
                rule TEXT, evidence_ids TEXT, evidence_key TEXT, outcome TEXT, reason TEXT, text TEXT,
                links TEXT, shown_at TEXT);
             INSERT INTO profiles VALUES('old', 'Legacy fixture', 'device', 'first', 'last');
             INSERT INTO utterance_log VALUES(8, 'ts', 'device', 'old', 'https://fixture.test/', 'revisit',
                '[\"visit:8\"]', 'evidence', 'bubble', 'ok', 'Legacy protected text', '[]', 'shown');
             PRAGMA user_version=1;",
        ).unwrap();
    }
    let original = std::fs::read(&legacy).unwrap();
    for _ in 0..2 {
        let db = open_memory(&current, &[b'p'; 32]).unwrap();
        let name: String = db
            .query_row(
                "SELECT name FROM profiles WHERE profile_id='old'",
                [],
                |row| row.get(0),
            )
            .unwrap();
        assert_eq!(name, "Legacy fixture");
        let prior: (i64, i64) = db
            .query_row(
                "SELECT count(*), min(id) FROM utterance_log WHERE shown_at='shown'",
                [],
                |row| Ok((row.get(0)?, row.get(1)?)),
            )
            .unwrap();
        assert_eq!(prior, (1, 8));
    }
    assert_eq!(std::fs::read(&legacy).unwrap(), original);
    assert!(
        !std::fs::read(&current)
            .unwrap()
            .starts_with(b"SQLite format 3")
    );
    std::fs::remove_dir_all(home).unwrap();
}
