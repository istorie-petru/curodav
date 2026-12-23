"""The phones' client of /api/v1, in Kotlin: ApiModels.kt (what calls answer and what they send) and ApiCalls.kt (a typed call for every operation), for the
SDK of the curodav-android repository. Used by build_api_clients.py.

The phones read leniently, as the hand-written SDK does: every field has a default, unknown fields are passed over, and a null where
none belongs becomes the default, so an app works with an older or a newer server. What a call sends (the ...Body models) is the
other way round: a field that must be sent has no default, and one left at null is not sent, which keeps what is stored. canon: 23. Spheres and the ecosystem
"""

from __future__ import annotations

import json
import re
from typing import Any

PACKAGE = "org.curodav.sdk.api"
KEYWORDS = {"as", "break", "class", "continue", "do", "else", "false", "for", "fun", "if", "in", "interface", "is", "null", "object", "package", "return",
            "super", "this", "throw", "true", "try", "typealias", "typeof", "val", "var", "when", "while"}
SIMPLE = {"string": "String", "integer": "Long", "number": "Double", "boolean": "Boolean"}
EMPTY = {"String": '""', "Long": "0", "Double": "0.0", "Boolean": "false", "JsonObject": "JsonObject(emptyMap())", "JsonElement": "JsonNull"}


def sent(doc: dict[str, Any]) -> set[str]:
    """The models that calls send, with the ones inside them."""
    schemas = doc.get("components", {}).get("schemas", {})
    found: set[str] = set()
    waiting = [c["schema"] for ways in doc["paths"].values() for op in ways.values()
               for mime, c in op.get("requestBody", {}).get("content", {}).items() if "json" in mime]
    while waiting:
        for one in re.findall(r'"#/components/schemas/(\w+)"', json.dumps(waiting.pop())):
            if one not in found:
                found.add(one)
                waiting.append(schemas[one])
    return found


def kind(schema: dict[str, Any] | None, sends: bool = False) -> str:
    """A JSON schema as a Kotlin type. Where the server takes text or something else, the phone sends what the model marks as
    meant (x-sent-as: a field the server reads as a number either way), else a list where one is taken, else the text."""
    if not schema:
        return "JsonElement"
    if sends and schema.get("x-sent-as") in SIMPLE:
        return SIMPLE[schema["x-sent-as"]]
    if "$ref" in schema:
        return schema["$ref"].rsplit("/", 1)[-1]
    if "const" in schema or "enum" in schema:
        values = schema.get("enum", [schema.get("const")])
        return "String" if all(isinstance(v, str) for v in values) else "Boolean" if all(isinstance(v, bool) for v in values) else "Long" if all(type(v) is int for v in values) else "JsonElement"
    if "anyOf" in schema:
        parts = [s for s in schema["anyOf"] if s.get("type") != "null"]
        found = list(dict.fromkeys(kind(s, sends) for s in parts))
        if sends and len(found) > 1:
            found = [k for k in found if k.startswith("List<")][:1] or [k for k in ("String", "Boolean", "Double") if k in found][:1] or found
        one = found[0] if len(found) == 1 else "Double" if set(found) == {"Long", "Double"} else "JsonElement"
        return one + "?" if len(parts) < len(schema["anyOf"]) and one != "JsonElement" else one
    what = schema.get("type")
    if what == "array":
        return f"List<{kind(schema.get('items'), sends)}>" if not schema.get("prefixItems") else "List<JsonElement>"
    if what == "object":
        extra = schema.get("additionalProperties")
        return f"Map<String, {kind(extra, sends)}>" if isinstance(extra, dict) and extra else "JsonObject"
    return SIMPLE.get(what or "", "JsonElement")


def default(type_: str) -> str:
    if type_.endswith("?"):
        return "null"
    if type_.startswith("List<"):
        return "emptyList()"
    if type_.startswith("Map<"):
        return "emptyMap()"
    return EMPTY.get(type_, f"{type_}()")


def name(text: str) -> str:
    return f"`{text}`" if text in KEYWORDS else text if re.fullmatch(r"[A-Za-z_]\w*", text) else re.sub(r"\W+", "_", text).strip("_")


def _doc(text: str, indent: str = "") -> list[str]:
    text = " ".join(text.split()).replace("*/", "* /").replace("/*", "/ *")
    return [f"{indent}/** {text} */"] if text else []


def _about(schema: dict[str, Any]) -> str:
    """What the closed sets of a model hold, since they are plain strings here."""
    notes = []
    for key, field in schema.get("properties", {}).items():
        for part in (field, *field.get("anyOf", [])):
            if "enum" in part:
                notes.append(f"`{key}`: {', '.join(str(v) or 'empty' for v in part['enum'])}.")
    return " ".join([schema.get("description") or "", *notes])


def models(doc: dict[str, Any], note: str) -> str:
    out = [f"// {note}", "// Every field of an answer has a default, so an older server's still reads; in a ...Body, null is not sent. canon: 23. Spheres and the ecosystem",
           '@file:Suppress("PropertyName", "ConstructorParameterNaming")', "", f"package {PACKAGE}", "", "import kotlinx.serialization.SerialName", "import kotlinx.serialization.Serializable",
           "import kotlinx.serialization.json.JsonElement", "import kotlinx.serialization.json.JsonNull", "import kotlinx.serialization.json.JsonObject"]
    bodies = sent(doc)
    for title, schema in sorted(doc.get("components", {}).get("schemas", {}).items()):
        if title.startswith("Body_") or title in ("HTTPValidationError", "ValidationError"):  # forms are arguments of their call, not models
            continue
        out += ["", *_doc(_about(schema))]
        fields = schema.get("properties")
        if fields is None and "properties" not in schema and schema.get("type") != "object":
            out.append(f"typealias {title} = {kind(schema)}")
            continue
        if not fields:
            out += ["@Serializable", f"class {title}"]
            continue
        out += ["@Serializable", f"data class {title}("]
        for key, field in fields.items():
            type_, own = kind(field, title in bodies), name(key)
            if title in bodies:
                must = key in schema.get("required", [])
                first = type_ if must else type_.rstrip("?") + "? = null"
            else:
                first = f"{type_} = {default(type_)}"
            serial = "" if own.strip("`") == key else f"@SerialName({json.dumps(key)}) "
            out.append(f"    {serial}val {own}: {first},")
        out.append(")")
    return "\n".join(out) + "\n"


RUNTIME = '''
/** A file to send: its name, its bytes and what it is. */
class ApiFile(val name: String, val bytes: ByteArray, val mime: String = "application/octet-stream")

/** Every call of the server's API, typed: `client.api.listTasks()`. Failures are the client's own ([org.curodav.sdk.ApiException], [org.curodav.sdk.ServerUnreachable]). */
val CurodavClient.api: CurodavApi get() = CurodavApi(this)

class CurodavApi internal constructor(private val client: CurodavClient) {
    private suspend fun send(method: String, path: String, query: List<Pair<String, Any?>> = emptyList(), content: Any? = null, kind: ContentType? = null,
                             headers: List<Pair<String, String?>> = emptyList()): HttpResponse =
        client.check(client.http.request(client.url(path)) {
            this.method = HttpMethod.parse(method)
            client.authorize(this)
            for ((name, value) in query) if (value is Iterable<*>) value.forEach { parameter(name, it) } else if (value != null) parameter(name, value)
            for ((name, value) in headers) if (value != null) header(name, value)
            if (kind != null) contentType(kind)
            if (content != null) setBody(content)
        })

    private suspend inline fun <reified T> read(response: HttpResponse): T = JSON.decodeFromString(response.bodyAsText())

    private fun form(vararg fields: Pair<String, Any?>) = MultiPartFormDataContent(formData {
        for ((name, value) in fields) for (one in if (value is Iterable<*>) value else listOf(value)) when (one) {
            null -> Unit
            is ApiFile -> append(name, one.bytes, Headers.build {
                append(HttpHeaders.ContentType, one.mime)
                append(HttpHeaders.ContentDisposition, "filename=\\"${one.name.replace("\\"", "'")}\\"")
            })
            else -> append(name, one.toString())
        }
    })
'''
IMPORTS = """io.ktor.client.call.body
io.ktor.client.request.forms.MultiPartFormDataContent
io.ktor.client.request.forms.formData
io.ktor.client.request.header
io.ktor.client.request.parameter
io.ktor.client.request.request
io.ktor.client.request.setBody
io.ktor.client.statement.HttpResponse
io.ktor.client.statement.bodyAsText
io.ktor.http.ContentType
io.ktor.http.Headers
io.ktor.http.HttpHeaders
io.ktor.http.HttpMethod
io.ktor.http.contentType
io.ktor.http.encodeURLPathPart
kotlinx.serialization.json.Json
kotlinx.serialization.json.JsonElement
kotlinx.serialization.json.JsonObject
org.curodav.sdk.CurodavClient""".splitlines()


def _form_field(schema: dict[str, Any]) -> str:
    binary = lambda s: s.get("format") == "binary" or bool(s.get("contentMediaType"))  # noqa: E731
    if binary(schema):
        return "ApiFile"
    if schema.get("type") == "array" and binary(schema.get("items", {})):
        return "List<ApiFile>"
    if any(binary(s) for s in schema.get("anyOf", [])):
        return "ApiFile"
    return kind(schema).rstrip("?")


def calls(doc: dict[str, Any], operations: list[Any], note: str) -> str:
    schemas = doc.get("components", {}).get("schemas", {})
    out = [f"// {note}", "// canon: 23. Spheres and the ecosystem", '@file:Suppress("LocalVariableName", "FunctionParameterNaming")', "", f"package {PACKAGE}", "",
           *(f"import {i}" for i in IMPORTS), "", "private val JSON = Json { ignoreUnknownKeys = true; coerceInputValues = true }", RUNTIME.rstrip()]
    for op in operations:
        path = re.sub(r"\{(\w+)\}", lambda m: "${" + name(m.group(1)) + (".encodeURLPathPart()" if text[m.group(1)] else "") + "}",
                      op.path.lstrip("/")) if (text := {p["name"]: kind(p["schema"]) == "String" for p in op.params if p["in"] == "path"}) else op.path.lstrip("/")
        needed, may, query = [], [], []
        for p in op.params:
            type_, own = kind(p["schema"]).rstrip("?"), name(p["name"])
            if p["in"] == "path" or p.get("required"):
                needed.append(f"{own}: {type_}")
            else:
                may.append(f"{own}: {type_}? = null")
            if p["in"] == "query":
                query.append(f'"{p["name"]}" to {own}')
        may += [f"{name(p['name'])}: String? = null" for p in op.headers]
        content = ""
        if op.sends == "json":
            needed.append(f"body: {kind(op.body) if '$ref' in op.body else 'JsonObject'}")
            content = "content = body.toString(), kind = ContentType.Application.Json" if "$ref" not in op.body else "content = JSON.encodeToString(body), kind = ContentType.Application.Json"
        elif op.sends == "bytes":
            needed.append("body: ByteArray")
            content = "content = body, kind = ContentType.Application.OctetStream"
        elif op.sends == "form":
            shape = schemas.get(op.body.get("$ref", "").rsplit("/", 1)[-1], op.body)
            parts = []
            for key, field in shape.get("properties", {}).items():
                own, type_ = name(key), _form_field(field)
                (needed if key in shape.get("required", []) else may).append(f"{own}: {type_}" + ("" if key in shape.get("required", []) else "? = null"))
                parts.append(f'"{key}" to {own}')
            content = f"content = form({', '.join(parts)})"
        args = [f'"{op.method}"', f'"{path}"', *([f"listOf({', '.join(query)})"] if query else []), *([content] if content else []),
                *([f"headers = listOf({', '.join(f'\"{p["name"]}\" to {name(p["name"])}' for p in op.headers)})"] if op.headers else [])]
        sent = f"send({', '.join(args)})"
        head = f"    suspend fun {name(op.id)}({', '.join(needed + may)})"
        out += ["", *_doc(op.about, "    "), {"json": f"{head}: {kind(op.answer)} = read({sent})", "file": f"{head}: ByteArray = {sent}.body()", "none": f"{head} {{ {sent} }}"}[op.gives]]
    return "\n".join([*out, "}"]) + "\n"
