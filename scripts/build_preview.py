from __future__ import annotations

import argparse
import html
import json
from pathlib import Path


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build a portable responsive preview.html.")
    parser.add_argument("project_directory")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    project = Path(args.project_directory).expanduser().resolve()
    spec_path = project / "_work" / "content-spec.json"
    with spec_path.open("r", encoding="utf-8") as handle:
        spec = json.load(handle)

    title = html.escape(str(spec.get("project_title", "WeChat Image Post")))
    cover_file = html.escape(str(spec["cover"]["output"]), quote=True)
    figures: list[str] = []
    for page in spec.get("pages", []):
        filename = html.escape(str(page["output"]), quote=True)
        caption = html.escape(f"{int(page['number']):02d} / {page.get('title', '')}")
        figures.append(
            f'<figure><img src="{filename}" alt="{caption}" loading="lazy"><figcaption>{caption}</figcaption></figure>'
        )

    document = f"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width,initial-scale=1">
  <title>{title}</title>
  <style>
    :root {{ --paper:#f4e5c7; --ink:#111; --accent:#ff4b2b; --blue:#1747ff; }}
    * {{ box-sizing:border-box; }}
    body {{ margin:0; background:var(--paper); color:var(--ink); font-family:"Microsoft YaHei","PingFang SC","Noto Sans CJK SC",sans-serif; }}
    header {{ padding:38px clamp(22px,5vw,80px); background:var(--ink); color:#fff8e9; border-bottom:10px solid var(--accent); }}
    h1 {{ max-width:1120px; margin:0; font-size:clamp(32px,5vw,64px); line-height:1.1; }}
    header p {{ margin:12px 0 0; color:#d8cbb2; }}
    main {{ width:min(1240px,94vw); margin:34px auto 80px; }}
    .wide {{ display:block; width:100%; border:3px solid var(--ink); box-shadow:12px 14px 0 rgba(17,17,17,.14); }}
    .tools {{ display:flex; gap:12px; flex-wrap:wrap; margin:26px 0; }}
    .tools a {{ color:#fff; background:var(--blue); padding:10px 14px; text-decoration:none; font-weight:700; }}
    .grid {{ display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:28px; align-items:start; }}
    figure {{ margin:0; padding:10px; background:#fff8e9; border:3px solid var(--ink); box-shadow:9px 11px 0 rgba(17,17,17,.12); }}
    figure img {{ display:block; width:100%; }}
    figcaption {{ padding:10px 4px 2px; font-weight:700; }}
    @media (max-width:760px) {{ .grid {{ grid-template-columns:1fr; }} figure {{ padding:6px; }} }}
  </style>
</head>
<body>
  <header><h1>{title}</h1><p>Wide cover + {len(figures)} body cards · verification {html.escape(str(spec.get('verification_date', '')))}</p></header>
  <main>
    <img class="wide" src="{cover_file}" alt="公众号首图">
    <nav class="tools">
      <a href="../preview/contact-sheet.jpg">Contact sheet</a>
      <a href="../preview/mobile-strip.jpg">375px phone strip</a>
      <a href="../preview/cover-crops.jpg">Cover crops</a>
    </nav>
    <section class="grid">{''.join(figures)}</section>
  </main>
</body>
</html>
"""
    output_path = project / "output" / "preview.html"
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(document, encoding="utf-8")
    print(f"created {output_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

