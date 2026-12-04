use mib_core::{feed, open_memory};
use serde_json::json;
use std::path::PathBuf;

#[test]
fn recommender_clicks_keep_their_source_and_dated_rollups() {
    let path = PathBuf::from(format!("/tmp/mib-rust-feed-{}.sqlite3", std::process::id()));
    let db = open_memory(&path, &[b'f'; 32]).unwrap();
    let time = 1_799_000_000;
    let elapsed = 7 * 24 * 3600;
    let impression_id = "11111111-0000-0000-0000-000000000000";
    let impression = json!({"kind":"impression", "event_id":impression_id,
                            "video_id":"video000001", "title":"A fictional cooking recipe"});
    let click = json!({"kind":"recommendation","event_id":"22222222-0000-0000-0000-000000000000",
                       "impression_id":impression_id});
    let search = json!({"kind":"search","event_id":"33333333-0000-0000-0000-000000000000",
                        "video_id":"video000002","title":"요리 영상","url":"private-query-unique"});
    assert!(feed::receive(&db, "a", &impression, time).unwrap());
    assert!(!feed::receive(&db, "a", &impression, time).unwrap());
    assert!(!feed::receive(&db, "other-profile", &click, time + 5).unwrap());
    assert!(feed::receive(&db, "a", &click, time + 5).unwrap());
    assert!(feed::receive(&db, "a", &search, time + 8).unwrap());
    let parent: String = db
        .query_row(
            "SELECT impression_id FROM feed_events WHERE source='recommendation'",
            [],
            |row| row.get(0),
        )
        .unwrap();
    assert_eq!(parent, impression_id);
    let before = feed::report(&db, time + elapsed - 1).unwrap();
    assert!(before.collecting && before.topics.is_empty());
    let after = feed::report(&db, time + elapsed).unwrap();
    assert!(!after.collecting);
    let food = &after.topics["food"];
    assert_eq!(
        (food.impression, food.recommendation, food.search),
        (1, 1, 1)
    );

    assert!(feed::receive(&db, "a", &json!({"kind":"health","broken":true}), time + 10).unwrap());
    assert!(feed::report(&db, time + elapsed).unwrap().broken);
    assert!(
        feed::receive(
            &db,
            "a",
            &json!({"kind":"health","broken":false}),
            time + 11
        )
        .unwrap()
    );
    assert!(!feed::report(&db, time + elapsed).unwrap().broken);
    db.close().unwrap();
    std::fs::remove_file(path).unwrap();
}
