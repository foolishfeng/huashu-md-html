#!/usr/bin/env python3
"""
any_to_md.py — Convert any file to Markdown using Microsoft markitdown.

Supports: PDF, DOCX, PPTX, XLSX, XLS, HTML, CSV, JSON, XML, EPub, ZIP,
images (EXIF + optional LLM description), audio (with transcription),
YouTube URLs (with auto subtitles), Outlook .msg, and more.

Part of huashu-md-html skill — md is source, html is product.
"""
from __future__ import annotations

import argparse
import os
import sys
import re
from pathlib import Path


HELP_INSTALL = """\
markitdown is not installed. Install it with:

    pip install 'markitdown[all]'

Or, for a slimmer install (only the formats you need):

    pip install 'markitdown[pdf,docx,pptx,xlsx]'
"""


def ensure_markitdown():
    try:
        from markitdown import MarkItDown  # noqa: F401
    except ImportError:
        sys.stderr.write(HELP_INSTALL)
        sys.exit(2)


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description="Convert any file (or URL) to Markdown via Microsoft markitdown.",
    )
    p.add_argument(
        "source",
        help="File path or URL (http(s)://, file://, data:, YouTube URL).",
    )
    p.add_argument(
        "-o", "--output",
        help="Output .md path. If omitted, writes to <source-stem>.md in CWD; use '-' for stdout.",
    )
    p.add_argument(
        "--llm-describe",
        action="store_true",
        help="Enable LLM-based image description. Requires OPENAI_API_KEY.",
    )
    p.add_argument(
        "--llm-model",
        default=os.environ.get("MARKITDOWN_LLM_MODEL", "gpt-4o"),
        help="LLM model for image description (default: gpt-4o, or env MARKITDOWN_LLM_MODEL).",
    )
    p.add_argument(
        "--azure-doc-intel",
        default=os.environ.get("AZURE_DOC_INTEL_ENDPOINT"),
        help="Azure Document Intelligence endpoint for high-fidelity PDF OCR.",
    )
    p.add_argument(
        "--enable-plugins",
        action="store_true",
        help="Enable third-party markitdown plugins.",
    )
    p.add_argument(
        "--quiet",
        action="store_true",
        help="Suppress non-error stderr output.",
    )
    return p.parse_args()


def build_converter(args: argparse.Namespace):
    from markitdown import MarkItDown

    kwargs = {"enable_plugins": args.enable_plugins}

    if args.llm_describe:
        try:
            from openai import OpenAI
        except ImportError:
            sys.stderr.write(
                "--llm-describe requires the 'openai' package: pip install openai\n",
            )
            sys.exit(2)
        if not os.environ.get("OPENAI_API_KEY"):
            sys.stderr.write(
                "--llm-describe requires OPENAI_API_KEY environment variable.\n",
            )
            sys.exit(2)
        kwargs["llm_client"] = OpenAI()
        kwargs["llm_model"] = args.llm_model

    if args.azure_doc_intel:
        kwargs["docintel_endpoint"] = args.azure_doc_intel

    return MarkItDown(**kwargs)


def resolve_output_path(source: str, output: str | None) -> Path | None:
    if output == "-":
        return None
    if output:
        return Path(output)
    # Default: <source-stem>.md in CWD
    if source.startswith(("http://", "https://", "data:", "file://")):
        # URL → use a generic name
        return Path("converted.md")
    return Path(Path(source).stem + ".md")


def warn_known_pitfalls(source: str, content: str, quiet: bool) -> None:
    if quiet:
        return
    suffix = Path(source).suffix.lower() if "://" not in source else ""
    if suffix == ".pdf" and len(content.strip()) < 200:
        sys.stderr.write(
            "[hint] Output is very short — this PDF may be a scanned document.\n"
            "       Try --llm-describe or --azure-doc-intel for OCR.\n",
        )
    if suffix in {".pptx", ".ppt"}:
        sys.stderr.write(
            "[hint] PPTX text + speaker notes preserved; animations and layout are dropped.\n",
        )


import quopri
from markitdown import MarkItDown

def process_single_file(source: str, output: str | None, quiet: bool) -> bool:
    """
    处理单个文件：根据扩展名路由到物理提纯或标准 markitdown 转换。
    """
    source_path = Path(source)
    source_ext = source_path.suffix.lower()
    
    # 物理提纯路径 (MHTML)
    if source_ext in {'.mhtml', '.mht'}:
        try:
            with open(source, 'rb') as f:
                raw_binary = f.read()
            
            # 1. 物理级 Quoted-Printable 解码
            decoded_bytes = quopri.decodestring(raw_binary)
            for encoding in ['utf-8', 'gbk', 'cp1252']:
                try:
                    full_text = decoded_bytes.decode(encoding)
                    break
                except UnicodeDecodeError:
                    continue
            else:
                full_text = decoded_bytes.decode('utf-8', errors='ignore')

            # 1.5 [CRITICAL] 仅提取正文部分 (Discard Base64 Attachments)
            # MHTML 是多段结构，我们只需要 text/html 段，其余图片附件是膨胀根源
            html_match = re.search(r'Content-Type: text/html.*?(\r?\n\r?\n)(.*?)(?=------MultipartBoundary|$)', full_text, re.DOTALL | re.IGNORECASE)
            if html_match:
                html_text = html_match.group(2)
            else:
                # 降级：如果找不到边界，尝试寻找第一个 <html> 标签
                html_start = full_text.lower().find('<html')
                if html_start != -1:
                    html_text = full_text[html_start:]
                else:
                    html_text = full_text

            # 2. [AGGRESSIVE] 正则暴力剥离 (干掉 style/script/link/img)
            html_text = re.sub(r'<(style|script|link|meta|iframe|img|picture|video|canvas)[^>]*>.*?</\1>', '', html_text, flags=re.DOTALL | re.IGNORECASE)
            html_text = re.sub(r'<(link|meta|br|hr|img|input)[^>]*>', '', html_text, flags=re.IGNORECASE)
            html_text = re.sub(r'src="data:[^"]+"', 'src=""', html_text, flags=re.IGNORECASE)
            html_text = re.sub(r'href="data:[^"]+"', 'href=""', html_text, flags=re.IGNORECASE)

            # 3. 深度转换 (强制剥离所有富媒体和样式属性)
            from markdownify import markdownify
            content = markdownify(
                html_text, 
                strip=['script', 'style', 'nav', 'footer', 'aside', 'form', 'button', 'img', 'video', 'audio', 'iframe'],
                heading_style="ATX",
                bullets="-"
            )
            
            # 4. 后处理：清理连续空行和残留转义字符
            content = re.sub(r'\n{3,}', '\n\n', content)
            content = content.replace('\\_', '_') # 修复 markdownify 过度转义的问题
            
            out_path = resolve_output_path(source, output)
            if out_path is None:
                sys.stdout.write(content)
            else:
                out_path.parent.mkdir(parents=True, exist_ok=True)
                out_path.write_text(content, encoding="utf-8")
                if not quiet:
                    sys.stderr.write(f"[ok] {source} (MHTML 物理级激进提纯) → {out_path}\n")
            return True
        except Exception as exc:
            sys.stderr.write(f"[error] MHTML aggressive process failed for {source}: {exc}\n")
            return False

    # 标准 MarkItDown 路径
    try:
        # 这里需要重新构建 converter 以防状态干扰，或者传入外部实例
        # 为简化逻辑，我们在这里动态获取
        import os
        from openai import OpenAI
        
        kwargs = {"enable_plugins": False} # 默认关闭插件以提速
        converter = MarkItDown(**kwargs)
        
        result = converter.convert(source)
        content = result.text_content or ""
        
        out_path = resolve_output_path(source, output)
        if out_path is None:
            sys.stdout.write(content)
        else:
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(content, encoding="utf-8")
            if not quiet:
                sys.stderr.write(f"[ok] {source} → {out_path}\n")
        
        warn_known_pitfalls(source, content, quiet)
        return True
    except Exception as exc:
        sys.stderr.write(f"[error] markitdown failed for {source}: {exc}\n")
        return False

def main() -> int:
    ensure_markitdown()
    args = parse_args()

    # [NEW] 支持批量处理逻辑
    source = args.source
    output = args.output
    
    # 情况 1: 输入是目录
    if os.path.isdir(source):
        # 批量处理该目录下所有 mhtml 文件
        files = list(Path(source).glob("*.mhtml")) + list(Path(source).glob("*.mht"))
        if not files:
            sys.stderr.write(f"[warn] No MHTML files found in {source}\n")
            return 0
        
        dest_dir = Path(output) if output else Path(source)
        dest_dir.mkdir(parents=True, exist_ok=True)
        
        success_count = 0
        for f in files:
            out_f = dest_dir / (f.stem + ".md")
            if process_single_file(str(f), str(out_f), args.quiet):
                success_count += 1
        
        if not args.quiet:
            sys.stderr.write(f"[batch-ok] Processed {success_count}/{len(files)} files.\n")
        return 0 if success_count == len(files) else 1

    # 情况 2: 单文件处理 (原有逻辑)
    success = process_single_file(args.source, args.output, args.quiet)
    return 0 if success else 1


if __name__ == "__main__":
    raise SystemExit(main())
