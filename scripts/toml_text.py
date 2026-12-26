"""Writes text as TOML, for every script that writes a TOML file."""

import display_text


def toml_string(value):
    """Quote text as a TOML basic string; lone surrogates pass through, so reject them first."""
    out = ['"']
    for char in value:
        code = ord(char)
        if char == '"':
            out.append('\\"')
        elif char == "\\":
            out.append("\\\\")
        elif char == "\n":
            out.append("\\n")
        elif char == "\r":
            out.append("\\r")
        elif char == "\t":
            out.append("\\t")
        elif display_text.is_output_unsafe(char) and not 0xD800 <= code <= 0xDFFF:
            # TOML basic strings take \uXXXX and \UXXXXXXXX, never a surrogate
            out.append(f"\\u{code:04x}" if code <= 0xFFFF else f"\\U{code:08x}")
        else:
            out.append(char)
    out.append('"')
    return "".join(out)
