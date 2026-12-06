from torch.utils.cpp_extension import load
import os
import shlex
import torch.utils.cpp_extension as _cpp_extension

# PyTorch 2.7's Linux JIT linker does not quote -L paths. The workspace has
# spaces; quote only during this build without changing the algorithm or torch.
_original_lib_path = _cpp_extension.TORCH_LIB_PATH
try:
    if os.name != "nt":
        _cpp_extension.TORCH_LIB_PATH = shlex.quote(_original_lib_path)
    ca_sa = load(name="ca_sa", sources=os.path.join(os.path.dirname(__file__), "ca_sa.cpp"))
finally:
    _cpp_extension.TORCH_LIB_PATH = _original_lib_path

__all__ = ['ca_sa']
