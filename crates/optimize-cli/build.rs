fn main() {
    use std::env;

    if env::var("CARGO_CFG_TARGET_OS").as_deref() != Ok("macos") {
        return;
    }

    println!("cargo:rerun-if-changed=src/voice/macos.m");
    println!("cargo:rerun-if-changed=src/voice/Info.plist");
    cc::Build::new()
        .file("src/voice/macos.m")
        .flag("-fobjc-arc")
        .flag("-fobjc-arc-exceptions")
        .flag("-fblocks")
        .compile("oa_microphone");
    println!("cargo:rustc-link-lib=framework=AVFoundation");
    println!("cargo:rustc-link-lib=framework=Foundation");
    println!("cargo:rustc-link-lib=objc");

    // Both standalone executables need their own embedded microphone usage string.
    let root = env::var("CARGO_MANIFEST_DIR").unwrap();
    println!(
        "cargo:rustc-link-arg-bins=-Wl,-sectcreate,__TEXT,__info_plist,{root}/src/voice/Info.plist"
    );
}
