"""Interactive HTML backend — embeds the SVG with pan/zoom controls."""

from __future__ import annotations

from xml.sax.saxutils import escape as _xml_escape

from ..scene.nodes import Scene


class HtmlBackend:
    name = "html"

    def render(self, scene: Scene) -> str:
        from ..backends.svg import SvgBackend

        svg = SvgBackend().render(scene)
        # Make the svg responsive.
        svg = svg.replace("<svg ", '<svg id="ddplot-svg" ', 1)
        title = _xml_escape(scene.alt or "DDPlot chart")
        return (
            "<!DOCTYPE html>\n"
            "<html lang=\"en\"><head><meta charset=\"utf-8\">\n"
            f"<title>{title}</title>\n"
            "<style>\n"
            "body{margin:0;background:#fafafa;font-family:sans-serif;}\n"
            "#wrap{width:100vw;height:100vh;overflow:hidden;position:relative;}\n"
            "#ddplot-svg{width:100%;height:100%;transform-origin:center center;transition:transform .1s;}\n"
            ".bar{position:fixed;top:8px;left:8px;display:flex;gap:6px;z-index:10;}\n"
            "button{padding:6px 10px;border:1px solid #ccc;background:#fff;border-radius:4px;cursor:pointer;}\n"
            "</style></head><body>\n"
            "<div class=\"bar\">\n"
            "<button onclick=\"zoom(1.25)\">Zoom in</button>\n"
            "<button onclick=\"zoom(0.8)\">Zoom out</button>\n"
            "<button onclick=\"reset()\">Reset</button>\n"
            "</div>\n"
            f"<div id=\"wrap\">{svg}</div>\n"
            "<script>\n"
            "let scale=1,tx=0,ty=0;\n"
            "const svg=document.getElementById('ddplot-svg');\n"
            "function apply(){svg.style.transform=`translate(${tx}px,${ty}px) scale(${scale})`;}\n"
            "function zoom(f){scale*=f;apply();}\n"
            "function reset(){scale=1;tx=0;ty=0;apply();}\n"
            "let dragging=false,sx=0,sy=0;\n"
            "svg.addEventListener('mousedown',e=>{dragging=true;sx=e.clientX-tx;sy=e.clientY-ty;});\n"
            "window.addEventListener('mousemove',e=>{if(dragging){tx=e.clientX-sx;ty=e.clientY-sy;apply();}});\n"
            "window.addEventListener('mouseup',()=>dragging=false);\n"
            "svg.addEventListener('wheel',e=>{e.preventDefault();zoom(e.deltaY<0?1.1:0.9);},{passive:false});\n"
            "</script>\n"
            "</body></html>"
        )
