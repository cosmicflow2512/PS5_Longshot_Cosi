//! `longshot-builder dev console-prompts (--index <folder> | --romfs <folder>) --repo <dir> --out <folder> --cache <folder>
//! [--jobs N]`: the button prompts of other controllers (build-assets' `prompts`) into a console title folder's `prompts/`,
//! as a PC build's finish makes them (`Finish::prompts`), with no game folder built around them. host/prompts.c reads them
//! beside the game; without them the Button prompts row has the Switch's icons only, whatever it says.
//!
//! `--repo` is the tools' root: `third_party/kenney_input`, `third_party/kenney_input_keyboard` and
//! `assets/prompt_faces` (ps5/builder/make_kit.py copies the three into the kit's src). `--cache` keeps what was made
//! by exactly what it was made from, so a second build makes nothing again. The files hold the game's own font and
//! textures redrawn: they are made on the player's PC and stay there.

use build_assets::cache::Cache;
use build_assets::prompts;
use build_core::report::{Format, Reporter};
use std::path::PathBuf;
use std::process::ExitCode;

const USAGE: &str = "usage: longshot-builder dev console-prompts (--index <folder> | --romfs <folder>) --repo <dir> \
                     --out <folder> --cache <folder> [--jobs N]";

struct Args {
    index: Option<PathBuf>,
    romfs: Option<PathBuf>,
    repo: PathBuf,
    out: PathBuf,
    cache: PathBuf,
    jobs: usize,
}

fn parse(args: &[String]) -> std::result::Result<Args, String> {
    let (mut index, mut romfs, mut repo, mut out, mut cache) = (None, None, None, None, None);
    let mut jobs = 1usize;
    let mut it = args.iter();
    while let Some(a) = it.next() {
        let v = it.next().ok_or_else(|| format!("{a} needs a value"))?;
        match a.as_str() {
            "--index" => index = Some(PathBuf::from(v)),
            "--romfs" => romfs = Some(PathBuf::from(v)),
            "--repo" => repo = Some(PathBuf::from(v)),
            "--out" => out = Some(PathBuf::from(v)),
            "--cache" => cache = Some(PathBuf::from(v)),
            "--jobs" => jobs = v.parse().map_err(|_| format!("--jobs: not a number: {v}"))?,
            other => return Err(format!("unknown argument {other:?}")),
        }
    }
    if index.is_some() == romfs.is_some() {
        return Err("one of --index and --romfs is needed".into());
    }
    match (repo, out, cache) {
        (Some(repo), Some(out), Some(cache)) => Ok(Args { index, romfs, repo, out, cache, jobs: jobs.max(1) }),
        _ => Err("--repo, --out and --cache are each needed".into()),
    }
}

fn make(a: &Args) -> build_core::Result<String> {
    std::fs::create_dir_all(&a.out).map_err(|e| build_core::Error::io(&a.out, e))?;
    let romfs = super::console_lists::open_romfs(a.index.as_deref(), a.romfs.as_deref())?;
    let sources = prompts::Sources::in_checkout(&a.repo);
    let options = prompts::Options { jobs: a.jobs, ..Default::default() };
    let cache = Cache::open(&a.cache);
    let r = Reporter::stdout(Format::Text);
    let made = prompts::make(romfs.as_ref(), &sources, &a.out, &cache, &options, &r)?;
    Ok(format!("button prompts: {} parts made, {} kept", made.made.len(), made.kept.len()))
}

/// Runs the command on its arguments (after `console-prompts`).
pub fn run(args: &[String]) -> ExitCode {
    let args = match parse(args) {
        Ok(a) => a,
        Err(e) => {
            crate::output::error(format_args!("longshot-builder dev console-prompts: {e}\n{USAGE}"));
            return ExitCode::from(2);
        }
    };
    match make(&args) {
        Ok(line) => {
            crate::output::stdout(format_args!("{line}"));
            ExitCode::SUCCESS
        }
        Err(e) => {
            crate::output::error(format_args!("longshot-builder dev console-prompts: {e}"));
            ExitCode::FAILURE
        }
    }
}
