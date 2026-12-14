"""
Página pública donde el cliente ve y descarga su factura (mudanzasdelsur.es/factura/?t=…).

El CRM pone un `token` aleatorio en la factura emitida al mandarla por WhatsApp.
Esta función solo lee: devuelve lo que sale impreso en la factura, nada más
(ni teléfono ni correo del cliente, ni notas internas, ni el registro).

Acción (POST JSON a /factura_cliente/ver): {token} → datos públicos de la factura
"""
import json
import re
from datetime import datetime, timezone

from web_ia import origen_permitido

COLECCION = "facturas"
TOKEN_RE = re.compile(r"^[A-Za-z0-9_-]{20,64}$")
CAMPOS = ("tipo", "serie", "numero", "fechaExpedicion", "fechaOperacion", "lineas", "base", "iva", "total",
          "notas", "formaPago", "cobrado")
CAMPOS_FISCALES = ("nombre", "nif", "direccion", "cp", "localidad", "provincia")


class ErrorCliente(Exception):
    def __init__(self, status, mensaje):
        super().__init__(mensaje)
        self.status = status
        self.mensaje = mensaje


def publica(f):
    out = {k: f.get(k) for k in CAMPOS if f.get(k) is not None}
    out["emisor"] = {k: v for k, v in (f.get("emisor") or {}).items() if k in CAMPOS_FISCALES and v}
    out["cliente"] = {k: v for k, v in (f.get("cliente") or {}).items() if k in CAMPOS_FISCALES and v}
    out["lineas"] = [{k: l.get(k) for k in ("concepto", "cantidad", "precio", "ivaPct")} for l in (f.get("lineas") or [])]
    if f.get("anticipos"):
        out["anticipos"] = [{k: a.get(k) for k in ("numero", "base", "iva")} for a in f["anticipos"]]
    if f.get("rectifica"):
        out["rectifica"] = {k: f["rectifica"].get(k) for k in ("numero", "fecha", "motivo")}
    total = float(f.get("total") or 0)
    out["pendiente"] = round(max(0.0, total - float(f.get("cobrado") or 0)), 2)
    return out


def accion(nombre_accion, body, repo):
    if nombre_accion != "ver":
        raise ErrorCliente(404, "Acción desconocida.")
    token = (body or {}).get("token") or ""
    if not TOKEN_RE.match(token):
        raise ErrorCliente(404, "Este enlace no es válido.")
    f = repo.buscar(token)
    if not f or f.get("estado") != "emitida":
        raise ErrorCliente(404, "Este enlace no es válido o la factura ya no está disponible.")
    return {"ok": True, "factura": publica(f)}


class FirebaseRepo:
    def __init__(self):
        from firebase_admin import firestore
        self._db = firestore.client()

    def buscar(self, token):
        docs = list(self._db.collection(COLECCION).where("token", "==", token).limit(1).stream())
        return docs[0].to_dict() if docs else None


def handle(req, repo_factory=FirebaseRepo):
    origen = req.headers.get("Origin", "")
    cors = {"Access-Control-Allow-Origin": origen, "Vary": "Origin",
            "Access-Control-Allow-Methods": "POST, OPTIONS", "Access-Control-Allow-Headers": "Content-Type",
            "Access-Control-Max-Age": "3600"} if origen_permitido(origen) else {"Vary": "Origin"}

    def resp(obj, status=200):
        from firebase_functions import https_fn
        return https_fn.Response(json.dumps(obj, ensure_ascii=False), status=status, mimetype="application/json",
                                 headers={**cors, "Cache-Control": "no-store"})

    if req.method == "OPTIONS":
        return resp({}, 204 if origen_permitido(origen) else 403)
    if req.method != "POST" or not origen_permitido(origen):
        return resp({"ok": False, "error": "No permitido."}, 403)
    if (req.content_length or 0) > 10_000:
        return resp({"ok": False, "error": "Demasiado grande."}, 413)
    nombre_accion = (req.path or "").rstrip("/").rsplit("/", 1)[-1]
    try:
        body = json.loads(req.get_data(as_text=True) or "{}")
        return resp(accion(nombre_accion, body if isinstance(body, dict) else {}, repo_factory()))
    except ErrorCliente as e:
        return resp({"ok": False, "error": e.mensaje}, e.status)
    except Exception as e:  # noqa: BLE001
        print("factura_cliente error:", repr(e), datetime.now(timezone.utc).isoformat())
        return resp({"ok": False, "error": "Algo ha fallado. Escríbenos por WhatsApp y te la mandamos."}, 500)


try:
    from firebase_functions import https_fn, options

    @https_fn.on_request(region="europe-west1", memory=options.MemoryOption.MB_256, timeout_sec=30, max_instances=4)
    def factura_cliente(req: https_fn.Request) -> https_fn.Response:
        return handle(req)
except ImportError:  # pruebas locales sin firebase_functions
    pass
