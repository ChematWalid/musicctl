"""JSON-RPC 2.0 over HTTP for local clients (`musicctl serve`); the protocol is in SPEC.md."""

from .service import Service
from .serving import serve
from .transport import MAX_REQUEST_BYTES, RpcServer

__all__ = ["MAX_REQUEST_BYTES", "RpcServer", "Service", "serve"]
