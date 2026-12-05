use serde_json::{Value, json};
use std::fs;
use std::path::PathBuf;
use std::process::Command;
use uuid::Uuid;

#[test]
fn validation_requires_approval_of_the_exact_plan_before_creating_a_run() {
    let home = PathBuf::from(format!("/tmp/mib-validation-{}", Uuid::new_v4().simple()));
    fs::create_dir(&home).unwrap();
    let file = home.join("plan.json");
    let mut plan = json!({
        "objective":"Check the Native Rust suite",
        "candidate":"f".repeat(40), "version":"0.5.0", "mode":"regression",
        "limit_seconds":30, "checks":["rust_tests"],
        "workspace":"/private/tmp/qa-source",
        "bundle":"/private/tmp/qa-app/Memex in Browser.app",
        "chrome_profile":"/private/tmp/qa-profile",
        "cargo":"/private/tmp/qa-tools/cargo", "node":"/private/tmp/qa-tools/node",
        "python":"/private/tmp/qa-tools/python"
    });
    fs::write(&file, plan.to_string()).unwrap();
    let preview = Command::new(env!("CARGO_BIN_EXE_mib-core"))
        .args(["validation", "preview"])
        .arg(&file)
        .env("MIB_HOME", &home)
        .output()
        .unwrap();
    assert!(
        preview.status.success(),
        "previewing an unapproved plan should be read only"
    );
    let preview: Value = serde_json::from_slice(&preview.stdout).unwrap();
    assert_eq!(preview["plan"]["checks"][0], "rust_tests");
    let original = preview["sha256"].as_str().unwrap();
    assert_eq!(original.len(), 64);
    plan["limit_seconds"] = json!(40);
    fs::write(&file, plan.to_string()).unwrap();
    let rejected = Command::new(env!("CARGO_BIN_EXE_mib-core"))
        .args(["validation", "run"])
        .arg(&file)
        .args(["--approve", original])
        .env("MIB_HOME", &home)
        .output()
        .unwrap();
    assert!(!rejected.status.success());
    assert!(String::from_utf8_lossy(&rejected.stderr).contains("approval does not match"));
    assert!(!home.join("validation").exists());
    fs::remove_dir_all(home).unwrap();
}
