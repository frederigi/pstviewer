"""
Sanitização de HTML de mensagens de e-mail.
Remove código executável malicioso (<script>, <object>, <embed>, event handlers on*),
bloqueia recursos/imagens externas (http/https) por padrão para evitar rastreamento
(tracking pixels / vazamento de IP), e preserva imagens internas (cid:), estilos e layout.
"""

from __future__ import annotations

import re
from typing import Tuple
import nh3

ALLOWED_TAGS = {
    "a",
    "abbr",
    "acronym",
    "address",
    "article",
    "aside",
    "b",
    "bdi",
    "bdo",
    "blockquote",
    "br",
    "caption",
    "center",
    "cite",
    "code",
    "col",
    "colgroup",
    "dd",
    "del",
    "details",
    "dfn",
    "div",
    "dl",
    "dt",
    "em",
    "figcaption",
    "figure",
    "font",
    "footer",
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
    "header",
    "hr",
    "i",
    "img",
    "ins",
    "kbd",
    "li",
    "main",
    "mark",
    "ol",
    "p",
    "pre",
    "q",
    "rp",
    "rt",
    "ruby",
    "s",
    "samp",
    "section",
    "small",
    "span",
    "strike",
    "strong",
    "style",
    "sub",
    "summary",
    "sup",
    "table",
    "tbody",
    "td",
    "tfoot",
    "th",
    "thead",
    "time",
    "tr",
    "tt",
    "u",
    "ul",
    "var",
    "wbr",
}

ALLOWED_ATTRIBUTES = {
    "*": {
        "align",
        "background",
        "bgcolor",
        "border",
        "cellpadding",
        "cellspacing",
        "class",
        "color",
        "data-blocked-bg",
        "dir",
        "height",
        "id",
        "lang",
        "style",
        "title",
        "valign",
        "width",
    },
    "a": {"href", "name", "target"},
    "col": {"span", "width"},
    "colgroup": {"span", "width"},
    "font": {"color", "face", "size"},
    "img": {
        "align",
        "alt",
        "border",
        "data-blocked-src",
        "data-cid",
        "height",
        "hspace",
        "src",
        "title",
        "vspace",
        "width",
    },
    "ol": {"start", "type"},
    "table": {"align", "bgcolor", "border", "cellpadding", "cellspacing", "summary", "width"},
    "td": {
        "abbr",
        "align",
        "axis",
        "background",
        "bgcolor",
        "colspan",
        "headers",
        "height",
        "nowrap",
        "rowspan",
        "scope",
        "valign",
        "width",
    },
    "th": {
        "abbr",
        "align",
        "axis",
        "background",
        "bgcolor",
        "colspan",
        "headers",
        "height",
        "nowrap",
        "rowspan",
        "scope",
        "valign",
        "width",
    },
    "tr": {"align", "bgcolor", "valign"},
}

CID_IMG_SRC_RE = re.compile(
    r'(<img\b[^>]*?)(?<![\w-])src\s*=\s*(["\']?)cid:([^"\'\s>]+)\2',
    re.IGNORECASE,
)
EXTERNAL_IMG_SRC_RE = re.compile(
    r'(<img\b[^>]*?)(?<![\w-])src\s*=\s*(["\']?)((?:https?:)?//[^"\'\s>]+)\2',
    re.IGNORECASE,
)
BLOCKED_IMG_SRC_RE = re.compile(
    r'(?<![\w-])data-blocked-src\s*=\s*(["\']?)([^"\'\s>]+)\1',
    re.IGNORECASE,
)
EXTERNAL_BG_ATTR_RE = re.compile(
    r'(?<![\w-])background\s*=\s*(["\']?)((?:https?:)?//[^"\'\s>]+)\1',
    re.IGNORECASE,
)
BLOCKED_BG_ATTR_RE = re.compile(
    r'(?<![\w-])data-blocked-bg\s*=\s*(["\']?)([^"\'\s>]+)\1',
    re.IGNORECASE,
)
EXTERNAL_CSS_URL_RE = re.compile(
    r'url\(\s*(["\']?)((?:https?:)?//[^)"\']+)\1\s*\)',
    re.IGNORECASE,
)
CSS_EXPRESSION_RE = re.compile(r"expression\s*\([^)]*\)", re.IGNORECASE)
HTML_TAG_STRIP_RE = re.compile(r"<[^>]+>")
WHITESPACE_RE = re.compile(r"\s+")


def block_external_resources(
    html_content: str,
    *,
    neutralize_css_urls: bool = True,
) -> Tuple[str, int]:
    """
    Bloqueia imagens e fundos externos (http://, https:// e //) para evitar
    tracking pixels e vazamento de IP/localização aproximada ao abrir o e-mail.
    Retorna `(html_bloqueado, total_recursos_externos)`.
    """
    if not html_content:
        return html_content, 0

    blocked_count = (
        len(BLOCKED_IMG_SRC_RE.findall(html_content))
        + len(BLOCKED_BG_ATTR_RE.findall(html_content))
    )

    def _block_img_src(match: re.Match) -> str:
        nonlocal blocked_count
        blocked_count += 1
        prefix = match.group(1)
        url = match.group(3)
        return f'{prefix}data-blocked-src="{url}"'

    def _block_bg_attr(match: re.Match) -> str:
        nonlocal blocked_count
        blocked_count += 1
        url = match.group(2)
        return f'data-blocked-bg="{url}"'

    result = EXTERNAL_IMG_SRC_RE.sub(_block_img_src, html_content)
    result = EXTERNAL_BG_ATTR_RE.sub(_block_bg_attr, result)

    if neutralize_css_urls:
        def _block_css_url(_match: re.Match) -> str:
            nonlocal blocked_count
            blocked_count += 1
            return "none"

        result = EXTERNAL_CSS_URL_RE.sub(_block_css_url, result)
    else:
        blocked_count += len(EXTERNAL_CSS_URL_RE.findall(result))

    return result, blocked_count


def restore_external_resources(html_content: str) -> Tuple[str, int]:
    """
    Restaura recursos externos previamente bloqueados (`data-blocked-src` e `data-blocked-bg`)
    quando o usuário autoriza explicitamente o carregamento para aquela mensagem.
    Retorna `(html_restaurado, total_recursos_externos)`.
    """
    if not html_content:
        return html_content, 0

    restored = BLOCKED_IMG_SRC_RE.sub(r'src="\2"', html_content)
    restored = BLOCKED_BG_ATTR_RE.sub(r'background="\2"', restored)
    restored = re.sub(
        r'\s*alt="\[Imagem externa bloqueada por segurança\]"',
        "",
        restored,
        flags=re.IGNORECASE,
    )

    external_count = (
        len(EXTERNAL_IMG_SRC_RE.findall(restored))
        + len(EXTERNAL_BG_ATTR_RE.findall(restored))
        + len(EXTERNAL_CSS_URL_RE.findall(restored))
    )
    return restored, external_count


def sanitize_email_html(raw_html: str) -> Tuple[str, int]:
    """
    Sanitiza o HTML removendo scripts/event-handlers executáveis,
    mapeando imagens internas `cid:` para resolução automática e bloqueando
    imagens/recursos externos por padrão (privacidade contra rastreamento).
    """
    if not raw_html:
        return "", 0

    def _replace_cid_img(match: re.Match) -> str:
        prefix = match.group(1)
        cid_val = match.group(3).strip("<>")
        return f'{prefix}data-cid="{cid_val}"'

    step1 = CID_IMG_SRC_RE.sub(_replace_cid_img, raw_html)
    step1 = CSS_EXPRESSION_RE.sub("none", step1)

    try:
        cleaned = nh3.clean(
            step1,
            tags=ALLOWED_TAGS,
            clean_content_tags={"script"},
            attributes=ALLOWED_ATTRIBUTES,
            url_schemes={"http", "https", "mailto", "data", "cid"},
            link_rel="noopener noreferrer",
            strip_comments=True,
        )
    except BaseException:
        # Fallback seguro caso nh3 dispare PanicException em HTML corrompido
        cleaned = re.sub(r"(?is)<script\b[^>]*>.*?</script>", "", step1)

    return block_external_resources(cleaned, neutralize_css_urls=False)


def html_to_plain_text(html_content: str) -> str:
    """Extrai texto plano legível quando a mensagem só possuir corpo HTML."""
    if not html_content:
        return ""
    text = re.sub(r"(?i)<br\s*/?>", "\n", html_content)
    text = re.sub(r"(?i)</p\s*>", "\n\n", text)
    text = re.sub(r"(?i)</div\s*>", "\n", text)
    text = re.sub(r"(?i)</tr\s*>", "\n", text)
    text = HTML_TAG_STRIP_RE.sub(" ", text)
    lines = [WHITESPACE_RE.sub(" ", ln).strip() for ln in text.splitlines()]
    return "\n".join(ln for ln in lines if ln).strip()


def make_snippet(plain_text: str | None, max_len: int = 280) -> str:
    if not plain_text:
        return ""
    compact = WHITESPACE_RE.sub(" ", plain_text).strip()
    if len(compact) <= max_len:
        return compact
    return compact[: max_len - 3] + "..."
