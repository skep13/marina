// A single fixed GitHub query. No model-controlled commands, credentials,
// file contents, issue bodies or arbitrary API paths cross the IPC boundary.
use serde_json::{json, Value};
use std::{
    io::Read,
    path::Path,
    process::{Command, Stdio},
    thread,
    time::{Duration, Instant},
};

const QUERY: &str = r#"query($owner: String!, $name: String!) {
  viewer { login }
  repository(owner: $owner, name: $name) {
    nameWithOwner
    defaultBranchRef {
      name
      target { ... on Commit {
        history(first: 6) { nodes { abbreviatedOid messageHeadline committedDate author { user { login } } } }
      }}
    }
    pullRequests(first: 5, states: [OPEN], orderBy: {field: UPDATED_AT, direction: DESC}) {
      nodes { number title headRefName isDraft updatedAt author { login } }
    }
    issues(first: 5, states: [OPEN], orderBy: {field: UPDATED_AT, direction: DESC}) {
      nodes { number title updatedAt assignees(first: 4) { nodes { login } } }
    }
  }
}"#;

fn repository_parts(repo: &str) -> Result<(&str, &str), String> {
    let (owner, name) = repo.split_once('/').unwrap_or_default();
    if owner.is_empty()
        || owner.len() > 39
        || name.is_empty()
        || name.len() > 100
        || name == "."
        || name == ".."
        || !owner
            .bytes()
            .all(|c| c.is_ascii_alphanumeric() || c == b'-')
        || !name
            .bytes()
            .all(|c| c.is_ascii_alphanumeric() || b"._-".contains(&c))
    {
        return Err("Use a repository name like skep13/marina.".into());
    }
    Ok((owner, name))
}

fn run(cmd: &mut Command) -> Option<String> {
    let mut child = cmd
        .stdin(Stdio::null())
        .stderr(Stdio::null())
        .stdout(Stdio::piped())
        .spawn()
        .ok()?;
    let stdout = child.stdout.take()?;
    let reader = thread::spawn(move || {
        let mut bytes = Vec::new();
        stdout.take(512_001).read_to_end(&mut bytes).ok()?;
        (bytes.len() <= 512_000).then(|| String::from_utf8_lossy(&bytes).into_owned())
    });
    let start = Instant::now();
    loop {
        match child.try_wait() {
            Ok(Some(status)) if status.success() => return reader.join().ok().flatten(),
            Ok(Some(_)) => return None,
            Ok(None) if start.elapsed() < Duration::from_secs(6) => {
                thread::sleep(Duration::from_millis(30))
            }
            _ => {
                let _ = child.kill();
                let _ = child.wait();
                return None;
            }
        }
    }
}

fn clean(value: &str) -> String {
    let lower = value.to_ascii_lowercase();
    if [
        "github_pat_",
        "ghp_",
        "gho_",
        "ghs_",
        "sk-",
        "bearer ",
        "password=",
        "token=",
        "private key",
    ]
    .iter()
    .any(|s| lower.contains(s))
    {
        return "[redacted]".into();
    }
    value
        .split_whitespace()
        .collect::<Vec<_>>()
        .join(" ")
        .chars()
        .take(140)
        .collect()
}
fn field(value: &Value) -> String {
    clean(value.as_str().unwrap_or(""))
}
fn summarize(payload: &Value, expected: &str) -> Option<String> {
    let repo = &payload["data"]["repository"];
    let name = repo["nameWithOwner"].as_str()?;
    if !name.eq_ignore_ascii_case(expected) || payload.get("errors").is_some() {
        return None;
    }
    let branch = &repo["defaultBranchRef"];
    let mut lines = vec![format!(
        "GitHub · {} · signed in as {}",
        name,
        field(&payload["data"]["viewer"]["login"])
    )];
    if branch.is_null() {
        lines.push("No default branch.".into());
    } else {
        lines.push(format!("Recent commits on {}", field(&branch["name"])));
        for c in branch["target"]["history"]["nodes"].as_array()? {
            lines.push(format!(
                "{} {} {} {}",
                field(&c["committedDate"]),
                field(&c["abbreviatedOid"]),
                field(&c["author"]["user"]["login"]),
                field(&c["messageHeadline"])
            ));
        }
    }
    for (key, label) in [
        ("pullRequests", "Open pull requests"),
        ("issues", "Open issues"),
    ] {
        let nodes = repo[key]["nodes"].as_array()?;
        lines.push(format!(
            "{label} · {}",
            if nodes.is_empty() {
                "none"
            } else {
                "latest updates"
            }
        ));
        for item in nodes {
            let detail = if key == "pullRequests" {
                format!(
                    "{}{} · {}",
                    if item["isDraft"] == true {
                        "draft "
                    } else {
                        ""
                    },
                    field(&item["headRefName"]),
                    field(&item["author"]["login"])
                )
            } else {
                let users = item["assignees"]["nodes"]
                    .as_array()?
                    .iter()
                    .map(|u| field(&u["login"]))
                    .collect::<Vec<_>>();
                if users.is_empty() {
                    "unassigned".into()
                } else {
                    format!("assigned to {}", users.join(", "))
                }
            };
            lines.push(format!(
                "#{} {} · {} · {}",
                item["number"].as_u64()?,
                field(&item["title"]),
                detail,
                field(&item["updatedAt"])
            ));
        }
    }
    Some(lines.join("\n"))
}

fn remote(repo: &str) -> Result<String, String> {
    let (owner, name) = repository_parts(repo)?;
    let gh = ["/opt/homebrew/bin/gh", "/usr/local/bin/gh"]
        .into_iter()
        .find(|p| Path::new(p).is_file())
        .ok_or("Install GitHub CLI to connect.")?;
    let raw = run(Command::new(gh)
        .current_dir("/")
        .env("GH_PROMPT_DISABLED", "1")
        .env_remove("GH_TOKEN")
        .env_remove("GITHUB_TOKEN")
        .args([
            "api",
            "graphql",
            "--hostname",
            "github.com",
            "-f",
            &format!("query={QUERY}"),
            "-f",
            &format!("owner={owner}"),
            "-f",
            &format!("name={name}"),
        ]))
    .ok_or("GitHub unavailable. Check your network, CLI sign-in and repository access.")?;
    serde_json::from_str(&raw)
        .ok()
        .and_then(|v| summarize(&v, repo))
        .ok_or_else(|| "Could not verify the GitHub repository response.".into())
}

fn local_marina() -> Option<String> {
    let root = std::path::PathBuf::from(std::env::var_os("HOME")?).join("marina");
    let git = |args: &[&str]| {
        run(Command::new("/usr/bin/git")
            .current_dir(&root)
            .env("GIT_TERMINAL_PROMPT", "0")
            .args(["--no-optional-locks", "-c", "core.fsmonitor=false"])
            .args(args))
    };
    let origin = git(&["config", "--get", "remote.origin.url"])?;
    if !matches!(
        origin.trim().trim_end_matches(".git"),
        "https://github.com/skep13/marina" | "git@github.com:skep13/marina"
    ) {
        return None;
    }
    let status = git(&[
        "status",
        "--porcelain=v1",
        "--branch",
        "--untracked-files=normal",
    ])?;
    let mut rows = status.lines();
    let branch = clean(rows.next()?.trim_start_matches("## "));
    let changed: Vec<_> = rows.collect();
    let untracked = changed.iter().filter(|l| l.starts_with("??")).count();
    let areas = [
        "desktop",
        "server",
        "satellite",
        "scripts",
        "app",
        "docs",
        "ios",
    ]
    .into_iter()
    .filter(|area| {
        changed.iter().any(|l| {
            l.get(3..)
                .is_some_and(|p| p.starts_with(&format!("{area}/")))
        })
    })
    .collect::<Vec<_>>();
    let head = git(&["log", "-1", "--format=%h %s"])?;
    Some(format!("Mac checkout · skep13/marina · {branch} (tracking info may be stale)\nHEAD {}\n{} tracked changes, {untracked} untracked entries. Areas: {}",clean(&head),changed.len()-untracked,areas.join(", ")))
}

#[tauri::command]
pub async fn github_work(repo: String, local: bool) -> Result<Value, String> {
    repository_parts(&repo)?;
    tauri::async_runtime::spawn_blocking(move || {
        let checkout = if local && repo.eq_ignore_ascii_case("skep13/marina") {
            local_marina()
        } else {
            None
        };
        let (online, error) = match remote(&repo) {
            Ok(s) => (Some(s), None),
            Err(e) => (None, Some(e)),
        };
        json!({"remote": online,"local": checkout,"error":error})
    })
    .await
    .map_err(|_| "Could not read project activity.".into())
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn repository_scope() {
        for bad in [
            "a/b/c",
            "a/..",
            "/b",
            "a/b?token=x",
            "a/b\n",
            "a/{repo}",
            "a/b#x",
        ] {
            assert!(repository_parts(bad).is_err());
        }
        assert!(repository_parts("skep13/marina").is_ok());
    }
    #[test]
    fn read_only_projection() {
        let input = json!({"data":{"viewer":{"login":"me"},"repository":{"nameWithOwner":"a/b",
            "defaultBranchRef":{"name":"main","target":{"history":{"nodes":[{"messageHeadline":"hello","message":"exclude"}]}}},
            "issues":{"nodes":[{"number":1,"title":"work","body":"exclude","assignees":{"nodes":[{"login":"me"}]}}]},
            "pullRequests":{"nodes":[{"number":2,"title":"ghp_hidden","headRefName":"branch","author":{"login":"me"}}]}}}});
        let out = summarize(&input, "a/b").unwrap();
        assert!(out.contains("assigned to me") && out.contains("hello") && out.contains("branch"));
        assert!(!out.contains("exclude") && !out.contains("ghp_hidden"));
        assert!(summarize(&input, "a/c").is_none());
    }
    #[test]
    #[ignore = "requires the local Marina checkout"]
    fn checkout_summary() {
        assert!(local_marina().unwrap().contains("Mac checkout"));
    }
}
