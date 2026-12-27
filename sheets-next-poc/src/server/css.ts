// Shared by the reader and the editor, so an author sees what readers will see.
import { BASE } from './config.ts';

export const CSS = `
@font-face{font-family:Taamey;src:url(${BASE}/fonts/TaameyFrankCLM-Medium.ttf);font-display:swap;unicode-range:U+0590-05FF,U+FB1D-FB4F,U+200E-200F,U+25CC}
@font-face{font-family:Taamey;src:url(${BASE}/fonts/TaameyFrankCLM-Bold.ttf);font-weight:700;font-display:swap;unicode-range:U+0590-05FF,U+FB1D-FB4F,U+200E-200F,U+25CC}
:root{--ink:#000;--soft:#666;--line:#e6e5e6;--wash:#fbfbfa;--page:#fff;--blue:#18345d;--serif:Taamey,"adobe-garamond-pro","EB Garamond",Garamond,Georgia,serif;--sans:Roboto,"Helvetica Neue",Helvetica,Arial,sans-serif}
*{box-sizing:border-box}
body{margin:0;background:var(--page);color:var(--ink);font:19px/1.6 var(--serif)}
a{color:inherit}
.site{display:flex;justify-content:space-between;align-items:center;padding:0 24px;height:60px;border-bottom:1px solid var(--line);font:16px var(--sans);background:var(--wash)}
.site a{text-decoration:none;color:var(--blue);font-weight:500}.site small{color:var(--soft);font-weight:400}
.layout{display:flex;justify-content:center;gap:48px;padding:48px 24px 120px}
.sheet{flex:0 1 700px;min-width:0}
.meta h1,#title{font-size:30px;line-height:1.3;font-weight:400;margin:0 0 8px;text-wrap:balance}
.block{position:relative;margin:0 0 26px;scroll-margin-top:80px}
.source{border-inline-start:4px solid var(--cat,var(--blue));padding-inline-start:20px}
.in1{margin-inline:30px}.in2{margin-inline:60px}.in3{margin-inline:90px}
.pane p,.text p,.comment p,.pane blockquote,.pane pre{margin:0}
.pane+.pane{margin-top:14px}
[lang=he]{font-size:1.12em}[lang=he] [lang=he]{font-size:1em}
.en [dir=rtl],.block [dir=rtl]{line-height:1.7}
.ref{display:block;font-style:normal;color:var(--soft);font-size:.9em}
.ref a{text-decoration:none}.ref a:hover{text-decoration:underline}
.prefix{color:var(--soft);margin-inline-end:6px}
.sourceTitle{font:500 17px/1.4 var(--sans);margin:0 0 8px}
.content p:empty{min-height:1.6em}
.content h2{font-weight:400;font-size:24px;line-height:1.35;text-align:center;margin:34px 0 18px;text-decoration:underline;text-decoration-color:var(--line);text-decoration-thickness:4px;text-underline-offset:7px}
.content ul,.content ol{margin:0;padding-inline-start:1.6em}
/* A Hebrew item in an English list still lines up with its own bullet. */
.content li>p{text-align:-webkit-match-parent;text-align:match-parent}
.content blockquote{margin:0;border-inline-start:3px solid var(--line);padding-inline-start:16px}
.content table{border-collapse:collapse;width:100%;table-layout:fixed}
.content td,.content th{padding:10px;border:1px solid var(--line);vertical-align:top;text-align:start;overflow-wrap:anywhere}
.content pre{font:inherit;white-space:pre-wrap;margin:0}
.content hr{border:0;border-top:1px solid var(--line);margin:18px 0}
.content{overflow-wrap:break-word}
.content sup{line-height:0}
figure{margin:0;text-align:center}figure img{max-width:100%;height:auto}figure iframe{width:100%;border:0}figure audio{width:100%}
.video{aspect-ratio:16/9}.video iframe{height:100%}
figcaption{color:var(--soft);font-size:.85em}figcaption .pane+.pane{margin-top:4px}
.missing,.addedBy{color:var(--soft);font-size:.85em;font-style:italic}
@media(min-width:640px){.panes.side{display:grid;grid-template-columns:1fr 1fr;gap:28px;direction:rtl}.panes.side .pane+.pane{margin-top:0}}
@media(max-width:640px){.layout{padding:28px 16px 80px}.in1{margin-inline:14px}.in2{margin-inline:28px}.in3{margin-inline:42px}}
@media print{.site,.view,aside{display:none!important}.block{break-inside:avoid-page}}
`.replace(/\n/g, '');

export const READER_CSS = `
.meta{margin-bottom:28px}.author{font:15px var(--sans);color:var(--soft);margin:0 0 14px}.author a{color:var(--blue);text-decoration:none}
.summary{color:var(--soft)}.summary p{margin:0 0 8px}
.view{display:flex;flex-wrap:wrap;gap:12px 24px;margin:0 0 28px;font:14px var(--sans)}
.view fieldset{border:0;padding:0;margin:0;display:flex}.view legend{position:absolute;clip-path:inset(50%)}
.view label{cursor:pointer}.view input{position:absolute;opacity:0}.view span{display:block;padding:5px 12px;border:1px solid var(--line);margin-inline-start:-1px;color:var(--soft)}
.view :checked+span{background:var(--blue);border-color:var(--blue);color:#fff}.view :focus-visible+span{outline:2px solid #4871bf;outline-offset:2px}
.sheet:has([value=he]:checked) .two>.en,.sheet:has([value=en]:checked) .two>.he{display:none}
.sheet:has([value=he]:checked) .panes,.sheet:has([value=en]:checked) .panes{display:block}
@media(min-width:640px){.sheet:has([value=side]:checked):has([value=both]:checked) .two{display:grid;grid-template-columns:1fr 1fr;gap:28px;direction:rtl}.sheet:has([value=side]:checked) .two .pane+.pane{margin-top:0}}
.fn{all:unset;cursor:pointer;color:var(--soft);padding:0 2px}.fn:focus-visible{outline:2px solid #4871bf}
.note[popover]{max-width:min(460px,90vw);margin:auto;border:1px solid var(--line);padding:18px 22px;box-shadow:0 4px 24px #0002;font-size:17px;font-style:normal}
.block:target{background:#edf4f7;box-shadow:0 0 0 12px #edf4f7}
aside{flex:0 0 220px;font:15px/1.5 var(--sans)}aside h2{font-size:16px;margin:0 0 8px;font-weight:500}aside ul{list-style:none;margin:0 0 24px;padding:0}aside li{margin:4px 0}aside a{color:var(--soft);text-decoration:none}aside a:hover{text-decoration:underline}
@media(max-width:980px){.layout{flex-direction:column}.sheet,aside{flex-basis:auto;width:100%;max-width:700px;margin-inline:auto}}
`.replace(/\n/g, '');
