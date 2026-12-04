use mib_core::{open_memory, topics, wiki};

#[test]
fn retained_observations_rebuild_topics_and_wiki_resolves_every_source() {
    let path = std::env::temp_dir().join(format!("mib-wiki-{}.sqlite3", std::process::id()));
    let mut db = open_memory(&path, &[b'w'; 32]).unwrap();
    let mut embedding = vec![0_u8; 1024];
    embedding[..4].copy_from_slice(&1_f32.to_le_bytes());
    for (page, title, body) in [
        (
            10,
            "Fictional park guides",
            "The violet path in the fictional park crosses a wooden bridge.",
        ),
        (
            11,
            "Fictional park signs",
            "A green triangle marks the entrance to the invented trail.",
        ),
        (
            12,
            "Health advice",
            "A doctor will diagnose the patient's symptoms this afternoon.",
        ),
        (
            13,
            "Financial advice",
            "The example discusses a personal bank account and tax return.",
        ),
    ] {
        db.execute(
            "INSERT INTO pages(id, url, title, body, embedding) VALUES (?1, ?2, ?3, ?4, ?5)",
            (
                page,
                format!("https://public.example/parks/{page}"),
                title,
                body,
                &embedding,
            ),
        )
        .unwrap();
    }
    for profile in ["a", "b"] {
        db.execute(
            "INSERT INTO profiles VALUES (?1,'Research','device','first','last')",
            [profile],
        )
        .unwrap();
    }
    for (page, profile, date) in [
        (10, "a", "2026-12-01"),
        (10, "b", "2026-12-02"),
        (10, "b", "2026-12-03"),
        (11, "b", "2026-12-03"),
        (12, "b", "2026-12-03"),
        (13, "b", "2026-12-03"),
    ] {
        db.execute(
            "INSERT INTO page_visits(page_id,profile_id,recorded_at,reading) VALUES(?1,?2,?3,'{}')",
            (page, profile, date),
        )
        .unwrap();
    }
    let projection = topics::build(&db).unwrap();
    let topic = &projection.topics[0];
    assert_eq!(topic.readings, 6);
    assert_eq!(topic.visits_by_day["2026-12-03"], 4);
    assert_eq!(projection.readings_by_profile["a"].count, 1);
    assert_eq!(projection.readings_by_profile["b"].count, 5);
    assert_eq!(projection.readings_by_profile["b"].name, "Research");
    let key = topic.key.clone();
    let candidates = wiki::candidates(&db, &key).unwrap();
    assert_eq!(
        candidates
            .iter()
            .map(|item| item.page_id)
            .collect::<Vec<_>>(),
        [10, 11]
    );
    assert_eq!(
        wiki::replace_with_selection(&mut db, &key, &candidates, "[1,2,3,100]", 10).unwrap(),
        Some(2)
    );
    assert_eq!(
        wiki::replace_with_selection(&mut db, &key, &candidates, "prose [1]", 10).unwrap(),
        None
    );
    let sentences = wiki::sentences(&db).unwrap();
    assert_eq!(sentences.len(), 2);
    assert_eq!(sentences[0].source.page_id, 11);
    assert!(sentences[0].source.url.ends_with("/11"));
    db.close().unwrap();

    let db = open_memory(&path, &[b'w'; 32]).unwrap();
    assert_eq!(topics::build(&db).unwrap(), projection);
    db.execute("DELETE FROM pages WHERE id=11", []).unwrap();
    assert_eq!(topics::build(&db).unwrap().topics[0].readings, 5);
    assert_eq!(wiki::sentences(&db).unwrap().len(), 1);
    db.execute(
        "UPDATE pages SET body=body || ' New discussion.' WHERE id=10",
        [],
    )
    .unwrap();
    assert!(wiki::sentences(&db).unwrap().is_empty());
    db.close().unwrap();
    std::fs::remove_file(path).unwrap();
}

#[test]
fn excludes_english_and_korean_health_and_finance_pages_as_sources() {
    let path =
        std::env::temp_dir().join(format!("mib-wiki-sensitive-{}.sqlite3", std::process::id()));
    let db = open_memory(&path, &[b'w'; 32]).unwrap();
    let examples = [
        "Compare our mortgage rates before submitting the application.",
        "The bank issued a new credit card to the customer.",
        "Metformin dosage is usually increased slowly after the initial dose.",
        "Check blood sugar levels every morning to track the result.",
        "신용점수는 기관에서 매주 새로 산정하는 값입니다.",
        "주택담보대출 신청을 하기 위해 서류를 제출합니다.",
        "혈압약은 일반 의약품과 복용 시점이 다를 수 있습니다.",
        "내일 오전에 병원에 들러 검사 결과를 확인합니다.",
    ];
    for (index, body) in examples.into_iter().enumerate() {
        let id = index as i64 + 1;
        db.execute(
            "INSERT INTO pages(id,url,title,body) VALUES (?1,?2,'Review fixture',?3)",
            (id, format!("https://public.example/review/{id}"), body),
        )
        .unwrap();
        db.execute("INSERT INTO page_visits(page_id,profile_id,recorded_at,reading) VALUES(?1,'a','2026-12-01','{}')",
                   [id]).unwrap();
        assert!(
            wiki::candidates(&db, &format!("page:{id}"))
                .unwrap()
                .is_empty()
        );
    }
    db.close().unwrap();
    std::fs::remove_file(path).unwrap();
}
