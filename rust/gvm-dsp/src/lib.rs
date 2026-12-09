//! GoVibeMix DSP module. Plain C style exports, no dependencies, no wasm-bindgen.
//! JavaScript allocates with `gvm_alloc`, copies a typed array in, calls a function, reads the result, then frees.
//! Phase 0 holds only a smoke test; analysis functions arrive in phase 1.

use std::alloc::{alloc, dealloc, Layout};

#[no_mangle]
pub extern "C" fn gvm_version() -> u32 {
    1
}

#[no_mangle]
pub extern "C" fn gvm_alloc(bytes: usize) -> *mut u8 {
    if bytes == 0 {
        return std::ptr::null_mut();
    }
    unsafe { alloc(Layout::from_size_align_unchecked(bytes, 8)) }
}

#[no_mangle]
pub extern "C" fn gvm_free(ptr: *mut u8, bytes: usize) {
    if !ptr.is_null() && bytes != 0 {
        unsafe { dealloc(ptr, Layout::from_size_align_unchecked(bytes, 8)) }
    }
}

/// Smoke test: sum of `len` f32 samples starting at `ptr`.
#[no_mangle]
pub extern "C" fn gvm_sum(ptr: *const f32, len: usize) -> f32 {
    if ptr.is_null() {
        return 0.0;
    }
    unsafe { std::slice::from_raw_parts(ptr, len) }.iter().sum()
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn sums() {
        let v = [1.0f32, 2.0, 3.5];
        assert_eq!(gvm_sum(v.as_ptr(), v.len()), 6.5);
        assert_eq!(gvm_sum(std::ptr::null(), 3), 0.0);
    }
}
