//! Small JSON ABI for the browser. Only this boundary uses raw pointers.
//! Callers must use `oa_alloc`, initialize that allocation, and pass its exact length.

#[no_mangle]
pub extern "C" fn oa_alloc(length: usize) -> *mut u8 {
    let allocation = vec![0_u8; length].into_boxed_slice();
    Box::into_raw(allocation) as *mut u8
}

/// # Safety
/// `pointer` must be a live allocation from oa_alloc or oa_invoke, with its exact length.
#[no_mangle]
pub unsafe extern "C" fn oa_free(pointer: *mut u8, length: usize) {
    if !pointer.is_null() {
        drop(Box::from_raw(std::ptr::slice_from_raw_parts_mut(
            pointer, length,
        )));
    }
}

/// Returns a packed (length << 32 | pointer) for a UTF-8 JSON response.
/// # Safety
/// `pointer` must reference `length` initialized bytes in the module's linear memory.
#[no_mangle]
pub unsafe extern "C" fn oa_invoke(pointer: *const u8, length: usize) -> u64 {
    let response = if length > 8 * 1024 * 1024 {
        "{\"error\":\"Input exceeds 8 MiB\"}".to_owned()
    } else {
        match std::str::from_utf8(std::slice::from_raw_parts(pointer, length)) {
            Ok(input) => prototype_api::invoke(input),
            Err(_) => "{\"error\":\"Input must be UTF-8\"}".to_owned(),
        }
    };
    let output = response.into_bytes().into_boxed_slice();
    let size = output.len() as u64;
    let address = Box::into_raw(output) as *mut u8 as u64;
    (size << 32) | (address & 0xffff_ffff)
}
