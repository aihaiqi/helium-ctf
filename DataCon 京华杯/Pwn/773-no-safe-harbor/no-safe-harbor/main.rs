//! no-safe-harbor: compiles a submitted Rust source as a `cdylib` under
//! `#[forbid(unsafe_code)]`, `dlopen`s it and calls `pub fn enter()`.

use std::ffi::CString;
use std::io::{self, BufRead, Read, Write};
use std::os::raw::{c_char, c_int, c_void};
use std::process::Command;

extern "C" {
    fn dlopen(filename: *const c_char, flag: c_int) -> *mut c_void;
    fn dlsym(handle: *mut c_void, symbol: *const c_char) -> *mut c_void;
    fn prctl(option: c_int, arg2: usize, arg3: usize, arg4: usize, arg5: usize) -> c_int;
    fn alarm(seconds: u32) -> u32;
}

const RTLD_NOW: c_int = 2;
const PR_SET_DUMPABLE: c_int = 4;

const MAX_SRC: usize = 64 * 1024;
const COMPILE_TIMEOUT_SECS: u32 = 20;
const RUN_TIMEOUT_SECS: u32 = 60;

const BANNED_WORDS: &[&str] = &[
    "use",
    "std",
    "alloc",
    "fs",
    "process",
    "env",
    "net",
    "os",
    "arch",
    "ptr",
    "extern",
    "transmute",
    "from_raw",
    "File",
    "Command",
    "OpenOptions",
    "TcpStream",
    "TcpListener",
    "UdpSocket",
    "libc",
    "dlopen",
    "dlsym",
    "mmap",
    "mprotect",
    "munmap",
    "syscall",
    "naked",
    "link_section",
    "no_mangle",
    "export_name",
    "proc_macro",
    "link",
    "GlobalAlloc",
    "global_allocator",
    "no_std",
    "panic_handler",
    "alloc_error_handler",
    "ManuallyDrop",
    "MaybeUninit",
    "union",
    "unwind",
    "catch_unwind",
    "resume_unwind",
    "backtrace",
    "fork",
    "vfork",
    "exec",
    "system",
    "popen",
    "shell",
    "ptrace",
    "seccomp",
    "personality",
    "pthread",
    "dl_iterate_phdr",
    "alloc",
    "leak",
    "asm",
    "global_asm",
    "option_env",
    "used",
];

const BANNED_SUBSTR: &[&str] = &["include", "/proc"];

const MAX_CHARS: usize = 42;

fn is_word_byte(b: u8) -> bool {
    b == b'_' || b.is_ascii_alphanumeric()
}

fn has_word(hay: &[u8], word: &str) -> bool {
    let w = word.as_bytes();
    if w.is_empty() || w.len() > hay.len() {
        return false;
    }
    let mut i = 0;
    while i + w.len() <= hay.len() {
        if &hay[i..i + w.len()] == w {
            let before = i == 0 || !is_word_byte(hay[i - 1]);
            let after = i + w.len() == hay.len() || !is_word_byte(hay[i + w.len()]);
            if before && after {
                return true;
            }
        }
        i += 1;
    }
    false
}

fn contains_substr(hay: &[u8], needle: &str) -> bool {
    let n = needle.as_bytes();
    !n.is_empty() && hay.windows(n.len()).any(|w| w == n)
}

fn is_ws(b: u8) -> bool {
    matches!(b, b' ' | b'\t' | b'\n' | 0x0b | 0x0c | b'\r')
}

fn has_fn_ptr(code: &[u8]) -> bool {
    let mut i = 0;
    while i + 2 <= code.len() {
        if code[i] == b'f' && code[i + 1] == b'n' {
            let before = i == 0 || !is_word_byte(code[i - 1]);
            let after = i + 2 == code.len() || !is_word_byte(code[i + 2]);
            if before && after {
                let mut j = i + 2;
                while j < code.len() && is_ws(code[j]) {
                    j += 1;
                }
                if j < code.len() && code[j] == b'(' {
                    return true;
                }
            }
        }
        i += 1;
    }
    false
}

fn code_only(src: &[u8]) -> Vec<u8> {
    let b = src;
    let mut out = Vec::with_capacity(b.len());
    let mut i = 0;
    while i < b.len() {
        let c = b[i];
        // raw string
        if c == b'r' && i + 1 < b.len() && (b[i + 1] == b'"' || b[i + 1] == b'#') {
            let mut j = i + 1;
            let mut hashes = 0usize;
            while j < b.len() && b[j] == b'#' {
                hashes += 1;
                j += 1;
            }
            if j < b.len() && b[j] == b'"' {
                out.extend_from_slice(&b[i..=j]);
                i = j + 1;
                while i < b.len() {
                    if b[i] == b'"' {
                        let mut k = i + 1;
                        let mut n = 0usize;
                        while k < b.len() && b[k] == b'#' && n < hashes {
                            n += 1;
                            k += 1;
                        }
                        if n == hashes {
                            out.extend_from_slice(&b[i..k]);
                            i = k;
                            break;
                        }
                    }
                    out.push(b[i]);
                    i += 1;
                }
                continue;
            }
        }
        // normal string
        if c == b'"' {
            out.push(c);
            i += 1;
            while i < b.len() {
                if b[i] == b'\\' && i + 1 < b.len() {
                    out.push(b[i]);
                    out.push(b[i + 1]);
                    i += 2;
                    continue;
                }
                out.push(b[i]);
                if b[i] == b'"' {
                    i += 1;
                    break;
                }
                i += 1;
            }
            continue;
        }
        // line comment
        if c == b'/' && i + 1 < b.len() && b[i + 1] == b'/' {
            out.push(b' ');
            i += 2;
            while i < b.len() && b[i] != b'\n' {
                i += 1;
            }
            continue;
        }
        // block comment
        if c == b'/' && i + 1 < b.len() && b[i + 1] == b'*' {
            out.push(b' ');
            let mut depth = 1usize;
            i += 2;
            while i < b.len() && depth > 0 {
                if b[i] == b'/' && i + 1 < b.len() && b[i + 1] == b'*' {
                    depth += 1;
                    i += 2;
                } else if b[i] == b'*' && i + 1 < b.len() && b[i + 1] == b'/' {
                    depth -= 1;
                    i += 2;
                } else {
                    i += 1;
                }
            }
            continue;
        }
        out.push(c);
        i += 1;
    }
    out
}

fn main() {
    unsafe {
        prctl(PR_SET_DUMPABLE, 0, 0, 0, 0);
    }
    std::env::remove_var("GZCTF_FLAG");
    let _ = serve();
}

fn serve() -> io::Result<()> {
    let stdin = io::stdin();
    let mut input = stdin.lock();

    println!("== no-safe-harbor ==");
    println!("submit a Rust source defining `pub fn enter()`");
    println!("send: <byte-length>\\n<source bytes>");
    io::stdout().flush()?;

    let mut line = String::new();
    if input.read_line(&mut line)? == 0 {
        return Ok(());
    }
    let n: usize = match line.trim().parse() {
        Ok(n) if n > 0 && n <= MAX_SRC => n,
        _ => {
            println!("invalid length");
            return Ok(());
        }
    };

    let mut raw = vec![0u8; n];
    input.read_exact(&mut raw)?;
    let src = String::from_utf8_lossy(&raw).into_owned();

    if !src.is_ascii() {
        println!("rejected: non-ASCII source");
        return Ok(());
    }
    let code = code_only(src.as_bytes());
    if code.contains(&b'"') {
        println!("rejected: string literals are not allowed");
        return Ok(());
    }
    if code.contains(&b'!') {
        println!("rejected: macros are not allowed (the `!` character is forbidden)");
        return Ok(());
    }
    let mut seen = [false; 128];
    let mut used = 0usize;
    for &b in &code {
        if !seen[b as usize] {
            seen[b as usize] = true;
            used += 1;
        }
    }
    if used > MAX_CHARS {
        println!("rejected: {used} distinct characters (limit {MAX_CHARS})");
        return Ok(());
    }
    for word in BANNED_WORDS {
        if has_word(&code, word) {
            println!("rejected: forbidden identifier `{word}`");
            return Ok(());
        }
    }
    for token in BANNED_SUBSTR {
        if contains_substr(&code, token) {
            println!("rejected: forbidden token `{token}`");
            return Ok(());
        }
    }
    let squished: Vec<u8> = code.iter().copied().filter(|&b| !is_ws(b)).collect();
    if contains_substr(&squished, "for<") {
        println!("rejected: higher-ranked lifetime syntax `for<...>` is not allowed");
        return Ok(());
    }
    if has_fn_ptr(&code) {
        println!("rejected: function-pointer types `fn(...)` are not allowed");
        return Ok(());
    }

    let dir = format!("/tmp/no-safe-harbor-{}", std::process::id());
    std::fs::create_dir_all(&dir)?;
    std::fs::write(format!("{dir}/user.rs"), &src)?;
    std::fs::write(
        format!("{dir}/main.rs"),
        "#![allow(unsafe_code)]\n\
         #[forbid(unsafe_code)]\n\
         mod user;\n\
         #[unsafe(no_mangle)]\n\
         pub extern \"C\" fn run() { user::enter(); }\n",
    )?;

    let output = Command::new("timeout")
        .arg(COMPILE_TIMEOUT_SECS.to_string())
        .arg("rustc")
        .args([
            "--edition",
            "2021",
            "--crate-type",
            "cdylib",
            "-C",
            "opt-level=2",
            "-C",
            "debug-assertions=off",
            "-C",
            "panic=abort",
            "-o",
            &format!("{dir}/plugin.so"),
            &format!("{dir}/main.rs"),
        ])
        .output()?;

    if !output.status.success() {
        println!("=== compile error ===");
        print!("{}", String::from_utf8_lossy(&output.stderr));
        io::stdout().flush()?;
        return Ok(());
    }

    println!("compiled, running...");
    io::stdout().flush()?;

    unsafe {
        alarm(RUN_TIMEOUT_SECS);
        let path = CString::new(format!("{dir}/plugin.so")).unwrap();
        let handle = dlopen(path.as_ptr(), RTLD_NOW);
        if handle.is_null() {
            println!("dlopen failed");
            return Ok(());
        }
        let symbol = CString::new("run").unwrap();
        let ptr = dlsym(handle, symbol.as_ptr());
        if ptr.is_null() {
            println!("missing run symbol");
            return Ok(());
        }
        let run: extern "C" fn() = std::mem::transmute(ptr);
        run();
    }

    println!("finished");
    io::stdout().flush()?;
    Ok(())
}
