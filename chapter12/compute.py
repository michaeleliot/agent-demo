"""Fresh JavaScriptCore context. No host functions or file bindings."""

import ctypes as ct
import sys
import resource

resource.setrlimit(resource.RLIMIT_CPU, (3, 3))
lib = ct.CDLL("/System/Library/Frameworks/JavaScriptCore.framework/JavaScriptCore")
P = ct.c_void_p


def bind(name, result, *args):
    fn = getattr(lib, name)
    fn.restype = result
    fn.argtypes = args
    return fn


ctx = bind("JSGlobalContextCreate", P, P)(None)
source = bind("JSStringCreateWithUTF8CString", P, ct.c_char_p)(sys.stdin.buffer.read())
error = P()
value = bind("JSEvaluateScript", P, P, P, P, P, ct.c_int, P)(
    ctx, source, None, None, 1, ct.byref(error)
)
s = bind("JSValueToStringCopy", P, P, P, P)(ctx, error.value or value, None)
if not s:
    sys.exit(1)
buf = ct.create_string_buffer(64000)
bind("JSStringGetUTF8CString", ct.c_size_t, P, P, ct.c_size_t)(s, buf, len(buf))
sys.stdout.buffer.write(buf.value)
