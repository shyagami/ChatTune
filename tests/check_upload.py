"""Executa o manipulador local no Duktape com DOM simulado, sem abrir arquivos."""
from ctypes import CDLL, c_char_p, c_int, c_void_p
from pathlib import Path

lib = CDLL("libduktape.so.207")
lib.duk_create_heap.restype = c_void_p
ctx = lib.duk_create_heap(None, None, None, None, None)
if not ctx:
    raise MemoryError
lib.duk_get_global_string.argtypes = [c_void_p, c_char_p]
lib.duk_push_string.argtypes = [c_void_p, c_char_p]
lib.duk_pcall.argtypes = [c_void_p, c_int]
lib.duk_destroy_heap.argtypes = [c_void_p]
source = Path(__file__).with_name("upload.html").read_text().split("<script>")[1].split("</script>")[0]
script = """
var campos = {
  "#arquivo": {files: [], addEventListener: function(k, f) { this[k] = f; }},
  "#estado": {textContent: ""}
};
var document = {querySelector: function(k) { return campos[k]; }};
""" + source + """
campos["#arquivo"].files = [{}];
campos["#arquivo"].change();
if (campos["#estado"].textContent !== "Preparando envio…") throw Error("Sem indicador");
campos["#arquivo"].files = [];
campos["#arquivo"].change();
if (campos["#estado"].textContent !== "") throw Error("Indicador residual");
"""
try:
    lib.duk_get_global_string(ctx, b"eval")
    lib.duk_push_string(ctx, script.encode())
    if lib.duk_pcall(ctx, 1):
        raise RuntimeError("Falha no teste JavaScript do indicador")
    print("OK: seleção e limpeza sem SSE")
finally:
    lib.duk_destroy_heap(ctx)
