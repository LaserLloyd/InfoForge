/* GENERATED part ui-colour.js: ThemeForge 2.6.0, drop-in bundle (ui-theme/).
   https://github.com/LaserLloyd/ThemeForge . Do not edit this copy: update the whole
   folder (python ui-theme/update.py) and keep app styles in the app.
   body sha256: 36df845444e1a26e */
/* ui-colour.js: a theme from the person's own colour (optional part of ThemeForge; needs ui-theme.js and
   ui-components.js). Directions: docs/parts/colour.md

     <div data-ui-colour></div>               the settings alone; the part `themes` has a card for them by itself
     UIComponents.ownColour.make({ colour: '#c2410c' });
     UIComponents.colourTheme('#c2410c', { name: 'Acme' });      // only the colours

   ui-theme.js keeps the finished stylesheet, so the theme is on the page before it is drawn; this part is
   needed only where people change it. */
(function (global) {
  'use strict';
  const UI = global.UIComponents, T = global.UITheme;
  if (!UI || !UI.part || !T || !T.own) { global.console.error('ui-colour.js needs ui-theme.js and ui-components.js before it'); return; }
  if (UI.ownColour) return;
  const doc = global.document, node = UI.node, t = UI.t, RELEASE = UI.version;

  /* ---- A theme from one colour ----
     The same steps as forgeui/theme.py, on the same recipe (forgeui/theme_recipe.json, put in by the build); a test
     compares the two, byte for byte. A change goes into both. */
  const RECIPE = {"rows":[["shade",".110 n.6 b",".220 n2.4 b"],["surface-void",".150 n.6 b",".915 n1.3 b"],["surface-0",".180 n.75 b",".975 n.45 b"],["surface-1",".208 n.9 b",".987 n.25 b"],["surface-2",".238 n1 b","1 0 b"],["surface-3",".272 n1.1 b",".955 n.8 b"],["surface-4",".306 n1.2 b",".930 n1.1 b"],["surface-sunken",".163 n.65 b",".958 n.8 b"],["surface-overlay",".252 n1.05 b","= surface-2"],["glass-1","= surface-2 / .76","= surface-2 / .82"],["glass-2","= surface-2 / .88","= surface-2 / .92"],["glass-3","= surface-0 / .94","= surface-0 / .92"],["glass-highlight","1 0 b / .045","1 0 b / .7"],["code-bg",".158 n.65 b",".205 n1.6 b"],["text-primary",".932 n.45 b",".225 n2 b","7 all"],["text-secondary",".765 n.9 b",".450 n2.4 b","6 surface-2, 4.5 all"],["text-tertiary",".690 n1.1 b",".510 n2.3 b","4.5 all"],["text-disabled",".585 n1.1 b",".610 n2 b","3 all"],["text-inverse","= surface-0","= surface-2"],["text-link",".770+ b.75 b",".480 b1 b","4.5 all"],["text-link-hover",".850+ b.5 b",".410 b.85 b","4.5 all"],["on-media","1 0 b","1 0 b"],["on-media-muted",".890 n.6 b",".935 n.8 b"],["accent","accent","accent"],["accent-hover","accent-hover","accent-hover"],["accent-pressed","accent-pressed","accent-pressed"],["accent-subtle","= accent / .17","= accent / .09"],["accent-muted","= accent / .28","= accent / .21"],["accent-glow","= accent / .35","= accent / .27"],["accent-rgb","{accent rgb}","{accent rgb}"],["on-accent","label accent accent-hover accent-pressed","label accent accent-hover accent-pressed"],["accent-2",".800 .110 s",".500 .090 s","4.5 surface-2"],["accent-2-subtle","= accent-2 / .12","= accent-2 / .09"],["cta","= accent","= accent"],["cta-hover","= accent-hover","= accent-hover"],["cta-pressed","= accent-pressed","= accent-pressed"],["on-cta","= on-accent","= on-accent"],["cta-shadow","0 6px 20px {accent / .24}","0 6px 20px {shade / .13}"],["cta-shadow-hover","0 10px 28px {accent / .34}","0 10px 28px {shade / .19}"],["highlight",".850 .130 90",".500 .106 72","4.5 surface-2"],["highlight-subtle","= highlight / .12","= highlight / .10"],["on-highlight","label highlight","label highlight"],["cta-gradient","linear-gradient(135deg, var(--accent-hover), var(--accent))","linear-gradient(135deg, var(--accent-hover), var(--accent))"],["border-subtle",".264 n1.05 b",".932 n.9 b"],["border",".312 n1.2 b",".868 n1.5 b"],["border-strong",".575 n1.4 b",".640 n2.4 b","3 surface-0 surface-1 surface-2"],["divider","= border-subtle","= border-subtle"],["focus-ring","= text-link","= text-link"],["glass-stroke","1 0 b / .075","= text-primary / .10"],["glass-stroke-strong","1 0 b / .15","= text-primary / .22"],["control-track",".540 n1 b",".640 n1.5 b","3 surface-0 surface-1 surface-2"],["selected","var(--text-link)","var(--text-link)"],["on-selected","var(--text-inverse)","var(--text-inverse)"],["unselected-border","var(--border-strong)","var(--border-strong)"],["unselected-fg","var(--text-tertiary)","var(--text-tertiary)"],["success",".730 .145 158",".530 .125 154","4.6 white | light"],["success-hover",".790 .125 161",".475 .112 154"],["success-subtle","= success / .13",".952 .024 160"],["success-text",".780 .135 160",".490 .115 154","4.5 surface-2 surface-3 surface-4 success-subtle"],["success-border","= success / .39","= success-text / .33"],["warning",".800 .145 82",".800 .150 80"],["warning-hover",".850 .130 86",".845 .140 84"],["warning-subtle","= warning / .13",".962 .034 88"],["warning-text",".820 .135 83",".505 .108 68","4.5 surface-2 surface-3 surface-4 warning-subtle"],["warning-border","= warning / .39","= warning-text / .33"],["danger",".690 .165 d",".550 .185 d","4.6 white | light"],["danger-hover",".765 .125 d",".490 .168 d"],["danger-subtle","= danger / .13",".950 .022 d"],["danger-text",".740 .145 d",".510 .172 d","4.5 surface-2 surface-3 surface-4 danger-subtle"],["danger-border","= danger / .39","= danger-text / .33"],["info",".710 .125 248",".520 .122 246","4.6 white | light"],["info-hover",".790 .095 247",".465 .110 246"],["info-subtle","= info / .13",".945 .017 240"],["info-text",".755 .110 247",".490 .115 246","4.5 surface-2 surface-3 surface-4 info-subtle"],["info-border","= info / .39","= info-text / .33"],["live",".775 .165 151",".520 .130 150","4.6 white | light"],["live-hover",".835 .140 153",".465 .116 150"],["live-subtle","= live / .14",".948 .022 155"],["live-text",".795 .150 152",".485 .121 150","4.5 surface-2 surface-3 live-subtle"],["live-border","= live / .41","= live-text / .34"],["idle","= warning",".520 .108 70","4.6 white | light"],["idle-hover","= warning-hover",".465 .098 69"],["idle-subtle","= idle / .13",".935 .026 84"],["idle-text","= warning-text",".500 .104 70","4.5 surface-2 surface-3 idle-subtle"],["idle-border","= idle / .35","= idle-text / .32"],["offline",".545 n1.3 b",".670 n2 b","4.6 white | dark"],["offline-hover",".630 n1.3 b",".730 n1.7 b"],["offline-subtle","= offline / .17",".938 n.7 b"],["offline-text",".710 n1.1 b",".500 n2.3 b","4.5 surface-2 surface-3 offline-subtle"],["offline-border","= offline / .41","= offline / .41"],["heartbeat",".715 .155 348",".500 .180 352","4.6 white | light"],["heartbeat-hover",".785 .120 346",".450 .162 352"],["heartbeat-subtle","= heartbeat / .13",".928 .026 345"],["heartbeat-text",".755 .135 347",".480 .173 352","4.5 surface-2 surface-3 heartbeat-subtle"],["heartbeat-border","= heartbeat / .39","= heartbeat-text / .33"],["on-success","label success","label success"],["on-warning","label warning","label warning"],["on-danger","label danger","label danger"],["on-info","label info","label info"],["on-live","label live","label live"],["on-idle","label idle","label idle"],["on-offline","label offline","label offline"],["on-heartbeat","label heartbeat","label heartbeat"],["notify","= text-link","= text-link"],["notify-idle",".342 n1.4 b",".845 n1.6 b"],["scrim","= shade / .66","= shade / .47"],["scrim-strong","= shade / .88","= shade / .80"],["scrim-light","= shade / .44","= shade / .27"],["scrim-media","linear-gradient(to top, {shade / .88}, {shade / 0})","linear-gradient(to top, {shade / .88}, {shade / 0})"],["backdrop-blur","14px","14px"],["media-filter","none","none"],["bubble-assistant-bg","= surface-2","= surface-2"],["bubble-assistant-text","= text-primary","= text-primary"],["bubble-user-bg",".345 b.42 b",".885 b.3 b","1.32 bubble-assistant-bg"],["bubble-user-text","= text-primary","= text-primary"],["bubble-user-border",".392 b.48 b",".820 b.42 b"],["quote-bar","= accent-2","= accent-2"],["mark-bg","= warning / .29",".925 .100 92"],["md-bold","1 0 b",".185 n1.6 b","7 surface-2"],["md-italic","= highlight","= highlight"],["md-bolditalic",".905 .095 92",".420 .090 68"],["md-bolditalic-glow","= md-bolditalic / .34","= md-bolditalic / .20"],["rp-speech","= text-primary","= text-primary"],["rp-action","= text-secondary","= text-secondary"],["rp-thought",".880 .070 s",".400 .070 s","4.5 surface-2"],["rp-whisper","= text-tertiary","= text-tertiary"],["rp-ooc","var(--text-tertiary)","var(--text-tertiary)"],["rp-shout",".780 .128 48",".515 .145 43","4.5 surface-2"],["rp-shout-glow","= rp-shout / .42","= rp-shout / .22"],["rp-critical",".742 .145 11",".470 .170 22","4.5 surface-2"],["rp-critical-glow","= rp-critical / .42","= rp-critical / .24"],["diff-add-bg",".730 .145 158 / .14",".530 .125 154 / .12"],["diff-add-text",".840 .110 162",".430 .103 154","4.5 diff-add-bg"],["diff-remove-bg",".690 .165 24 / .14",".550 .185 26 / .12"],["diff-remove-text",".795 .105 22",".455 .158 27","4.5 diff-remove-bg"],["syn-bg","= code-bg","= code-bg"],["syn-fg",".917 n.6 b",".921 n1.3 b","4.5 syn-bg"],["syn-comment",".630 n1.2 b",".672 n2.2 b","4 syn-bg"],["syn-keyword",".790 .108 k",".795 .104 k","4.5 syn-bg"],["syn-string",".835 .102 166",".830 .100 166","4.5 syn-bg"],["syn-number",".848 .118 77",".852 .118 77","4.5 syn-bg"],["syn-function",".792 .098 246",".790 .096 244","4.5 syn-bg"],["syn-title","= syn-function","= syn-function"],["syn-type",".825 .100 186",".830 .100 186","4.5 syn-bg"],["syn-variable",".805 .092 350",".800 .098 350","4.5 syn-bg"],["syn-attr",".880 .098 83",".885 .098 82","4.5 syn-bg"],["syn-tag","= syn-keyword","= syn-keyword"],["syn-builtin","= syn-type","= syn-type"],["syn-literal","= syn-number","= syn-number"],["syn-meta",".708 n1.1 b",".714 n1.9 b","4.5 syn-bg"],["syn-operator",".850 n1.2 b",".856 n1.8 b","4.5 syn-bg"],["syn-punctuation",".788 n1 b",".790 n1.8 b","4.5 syn-bg"],["syn-deletion",".795 .106 21",".800 .108 21","4.5 syn-bg"],["syn-addition",".842 .110 163",".852 .112 162","4.5 syn-bg"],["code-header-bg","color-mix(in srgb, var(--syn-fg) 7%, var(--syn-bg))","color-mix(in srgb, var(--syn-fg) 7%, var(--syn-bg))"],["code-stroke","color-mix(in srgb, var(--syn-fg) 16%, var(--syn-bg))","color-mix(in srgb, var(--syn-fg) 16%, var(--syn-bg))"],["cat-1","= text-link","= text-link"],["cat-2","= accent-2","= accent-2"],["cat-3","cat 1","cat 1","3 surface-0"],["cat-4","cat 2","cat 2","3 surface-0"],["cat-5","cat 3","cat 3","3 surface-0"],["cat-6","cat 4","cat 4","3 surface-0"],["cat-7","cat 5","cat 5","3 surface-0"],["cat-8","cat 6","cat 6","3 surface-0"],["cat-9","cat 7","cat 7","3 surface-0"],["cat-10","cat 8","cat 8","3 surface-0"],["cat-11","cat 9","cat 9","3 surface-0"],["cat-12","cat 10","cat 10","3 surface-0"],["chart-1","= cat-1","= cat-1"],["chart-2","= cat-2","= cat-2"],["chart-3","= cat-6","= cat-6"],["chart-4","= cat-5","= cat-5"],["chart-5","= cat-4","= cat-4"],["chart-6","= cat-3","= cat-3"],["chart-7","= cat-7","= cat-7"],["chart-8","= cat-8","= cat-8"],["chart-grid","1 0 b / .07","= text-primary / .09"],["chart-axis","= border-strong","= border-strong"],["canvas-mask","= shade / .72","= shade / .56"],["canvas-handle","= text-link","1 0 b"],["canvas-guide","= text-link / .55","= accent / .60"],["canvas-outline","= text-primary","= text-primary"],["shadow-1","0 1px 2px rgba(0,0,0,.30)","0 1px 3px {shade / .08}"],["shadow-2","0 6px 20px rgba(0,0,0,.40)","0 8px 22px {shade / .12}"],["shadow-3","0 18px 50px rgba(0,0,0,.55)","0 20px 54px {shade / .18}"],["shadow-4","0 32px 80px rgba(0,0,0,.66)","0 32px 80px {shade / .24}"],["shadow-glow","0 0 0 1px {accent / .30}, 0 8px 30px {accent / .26}","0 0 0 1px {accent / .26}, 0 8px 26px {shade / .16}"],["shadow-inset","inset 0 1px 0 rgba(255,255,255,.05)","inset 0 1px 0 rgba(255,255,255,.80)"],["selection-bg","= accent / .40","= accent / .20"],["selection-text","1 0 b","= text-primary"],["scrollbar-track","transparent","transparent"],["scrollbar-thumb",".345 n1.4 b",".845 n1.6 b"],["scrollbar-hover",".420 n1.6 b",".730 n1.9 b"],["surface-raised","var(--surface-3)","var(--surface-2)"],["surface-hover","var(--surface-4)","var(--surface-3)"],["surface-input","var(--surface-sunken)","var(--surface-2)"],["surface-sidebar","var(--surface-void)","var(--surface-1)"]],"black":{"surface-void":"0 0 b","surface-0":"0 0 b","surface-1":".140 n.6 b","surface-2":".185 n.8 b","surface-3":".215 n.95 b","surface-4":".245 n1.05 b","surface-sunken":".105 n.45 b","surface-overlay":".195 n.85 b","code-bg":".105 n.45 b","border-subtle":".262 n1 b","border":".350 n1.2 b","glass-stroke":"= text-link / .14","glass-stroke-strong":"= text-link / .28"},"not_tokens":["shade"],"chart_hues":[85,350,250,52,150,300,205,122,25,275,178,330],"danger_hues":[24,12,2,352,40,50,58,344],"corners":{"sharp":{"radius-xs":"2px","radius-sm":"3px","radius-md":"4px","radius-lg":"6px","radius-xl":"8px","radius-control":"3px","radius-container":"5px","radius-sheet":"8px"},"normal":{"radius-xs":"4px","radius-sm":"6px","radius-md":"12px","radius-lg":"16px","radius-xl":"20px","radius-control":"10px","radius-container":"16px","radius-sheet":"24px"},"soft":{"radius-xs":"6px","radius-sm":"10px","radius-md":"16px","radius-lg":"22px","radius-xl":"28px","radius-control":"16px","radius-container":"24px","radius-sheet":"32px"}}}, STEP = 0.004, WHITE = [255, 255, 255];  // theme-lint: allow
  const SURFACES = ['surface-0', 'surface-1', 'surface-2', 'surface-3', 'surface-4', 'surface-sunken', 'glass-3'];
  const rad = (d) => d * Math.PI / 180, turn = (d) => ((d % 360) + 360) % 360;
  const apart = (a, b) => { const d = Math.abs(a - b) % 360; return Math.min(d, 360 - d); };

  function parse(text) {
    const m = /^#?([0-9a-f]{3}|[0-9a-f]{6})$/i.exec(String(text).trim());
    if (!m) throw new Error(`"${text}" is not a colour`);
    const h = m[1].length === 6 ? m[1] : [...m[1]].map((c) => c + c).join('');
    return [0, 2, 4].map((i) => parseInt(h.slice(i, i + 2), 16));
  }
  const linear = (c) => { c /= 255; return c <= 0.04045 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4); };
  function toOklch(rgb) {
    const [r, g, b] = rgb.map(linear);
    const l = Math.pow(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b, 1 / 3);
    const m = Math.pow(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b, 1 / 3);
    const s = Math.pow(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b, 1 / 3);
    const a = 1.9779984951 * l - 2.4285922050 * m + 0.4505937099 * s, bb = 0.0259040371 * l + 0.7827717662 * m - 0.8086757660 * s;
    return [0.2104542553 * l + 0.7936177850 * m - 0.0040720468 * s, Math.hypot(a, bb), turn(Math.atan2(bb, a) * 180 / Math.PI)];
  }
  function channels(L, C, H) {
    const a = C * Math.cos(rad(H)), b = C * Math.sin(rad(H));
    const l = Math.pow(L + 0.3963377774 * a + 0.2158037573 * b, 3), m = Math.pow(L - 0.1055613458 * a - 0.0638541728 * b, 3), s = Math.pow(L - 0.0894841775 * a - 1.2914855480 * b, 3);
    return [4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s, -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s, -0.0041960863 * l - 0.7034186147 * m + 1.7076147010 * s];
  }
  function fromOklch(L, C, H) {
    const fits = (c) => channels(L, c, H).every((v) => v >= -0.0005 && v <= 1.0005);
    let low = 0, high = C;
    if (fits(C)) low = C; else for (let i = 0; i < 18; i++) { const middle = (low + high) / 2; if (fits(middle)) low = middle; else high = middle; }
    return channels(L, low, H).map((v) => { v = Math.min(1, Math.max(0, v)); return Math.floor((v <= 0.0031308 ? 12.92 * v : 1.055 * Math.pow(v, 1 / 2.4) - 0.055) * 255 + 0.5); });
  }
  const luminance = (rgb) => { const [r, g, b] = rgb.map(linear); return 0.2126 * r + 0.7152 * g + 0.0722 * b; };
  const contrast = (a, b) => { const x = luminance(a), y = luminance(b); return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05); };
  const over = (c, alpha, ground) => c.map((v, i) => Math.floor(v * alpha + ground[i] * (1 - alpha) + 0.5));
  function hslHue([r, g, b]) {
    const top = Math.max(r, g, b), d = top - Math.min(r, g, b);
    if (!d) return 0;
    return 60 * (top === r ? (((g - b) / d) % 6 + 6) % 6 : top === g ? (b - r) / d + 2 : (r - g) / d + 4);
  }
  const number = (v) => v.toFixed(3).replace(/0+$/, '').replace(/\.$/, '').replace('0.', '.') || '0';
  const hex = (rgb) => '#' + rgb.map((v) => v.toString(16).padStart(2, '0')).join('');

  function make(brand, light, second, black, corners) {
    const [L, C, H] = toOklch(brand), grey = C < 0.03, tint = light ? Math.min(0.012, 0.08 * C) : Math.min(0.021, 0.14 * C);
    const two = second && toOklch(second), scale = two ? Math.min(1.3, two[1] / 0.11) : 1;
    const S = two ? two[2] : !grey && apart(H, 188) < 48 ? 78 : 188, K = H >= 250 && H <= 330 && !grey ? H : 292;
    let D = RECIPE.danger_hues[0];
    const colours = {}, css = {}, other = black && !light ? RECIPE.black : {};

    const hueOf = (name, lightness) => {
      if (name === 'b') return H >= 74 && H <= 118 ? H - (H - 72) * 0.75 * Math.min(1, Math.max(0, (0.80 - lightness) / 0.22)) : H;
      return name === 's' ? S : name === 'k' ? K : name === 'd' ? D : parseFloat(name);
    };
    const lightOf = (text) => { const v = parseFloat(text); return text.endsWith('+') && !grey ? Math.max(v, Math.min(L, 0.87) + v - 0.77) : v; };
    const chromaOf = (text, hue) => (text[0] === 'n' ? parseFloat(text.slice(1)) * tint : text[0] === 'b' ? parseFloat(text.slice(1)) * C : parseFloat(text)) * (hue === 's' ? scale : 1);
    function flat(name) {
      if (name === 'white') return WHITE;
      const [colour, alpha] = colours[name];
      return alpha === 1 ? colour : over(colour, alpha, flat(name === 'glass-3' || name === 'canvas-mask' ? 'surface-0' : 'surface-2'));
    }
    function solve(lightness, chroma, hue, floors) {
      const at = (v) => fromOklch(v, chroma, hueOf(hue, v));
      let colour = at(lightness);
      for (const [floor, name] of floors) {
        const ground = flat(name), way = luminance(ground) < 0.18 ? STEP : -STEP;
        while (contrast(colour, ground) < floor + 0.03 && lightness > 0 && lightness < 1) { lightness = Math.min(1, Math.max(0, lightness + way)); colour = at(lightness); }
      }
      return colour;
    }
    const ink = fromOklch(0.19, Math.min(0.045, C * 0.4), hueOf('b', 0.19));
    const label = (names) => [WHITE, ink, [0, 0, 0]].find((c) => names.every((n) => contrast(c, flat(n)) >= 4.53));

    function accent() {
      const ground = flat('surface-1'), need = light ? 3.03 : 0.36 * contrast(flat('text-link'), ground), at = (v) => fromOklch(v, C, hueOf('b', v));
      let lightness = L, colour = brand;
      if (grey) { lightness = light ? Math.min(lightness, 0.40) : Math.max(lightness, 0.90); colour = at(lightness); }
      else if (contrast(colour, ground) < need) {
        if (light) while (contrast(colour, WHITE) < 4.7) { lightness -= STEP; colour = at(lightness); }
        else while (contrast(colour, ground) < need) { lightness += STEP; colour = at(lightness); }
      }
      while (contrast(colour, WHITE) < 4.53 && contrast(colour, ink) < 4.7) { lightness -= STEP; colour = at(lightness); }
      const lighter = at(Math.min(0.97, lightness + 0.035));
      let steps;
      if (contrast(colour, WHITE) < 4.53) {
        let down = lightness - 0.04;
        steps = [lighter, at(down)];
        while (contrast(steps[1], ink) < 4.6 && down < lightness) { down += STEP; steps[1] = at(down); }
      } else steps = contrast(lighter, WHITE) >= 4.6 && !light ? [lighter, at(lightness - 0.05)] : [at(lightness - 0.045), at(lightness - 0.09)];
      ['accent', 'accent-hover', 'accent-pressed'].forEach((n, i) => { colours[n] = [i ? steps[i - 1] : colour, 1]; });
      if (!grey) {
        const rules = RECIPE.rows.find((r) => r[0] === 'danger').slice(1, 3).map((cell) => cell.split(' ').map(parseFloat));
        const far = RECIPE.danger_hues.find((h) => rules.every(([l, c]) => [brand, colour].every((own) => apart(hslHue(fromOklch(l, c, h)), hslHue(own)) >= 32)));
        if (far !== undefined) D = far;
      }
    }
    function chart(n) {
      const hues = [...RECIPE.chart_hues];
      for (const own of grey ? [S] : [H, S]) hues.splice(hues.reduce((best, h, i) => apart(h, own) < apart(hues[best], own) ? i : best, 0), 1);
      return hues[n - 1];
    }
    const write = ([c, alpha]) => alpha === 1 ? hex(c) : `rgba(${c.join(',')},${number(alpha)})`;  // theme-lint: allow
    const cut = (text) => text.split('/').map((s) => s.trim());
    const fill = (m, inside) => {
      const [name, alpha] = cut(inside);
      return name.endsWith(' rgb') ? colours[name.slice(0, -4)][0].join(',') : `rgba(${colours[name][0].join(',')},${number(parseFloat(alpha))})`;  // theme-lint: allow
    };
    function floorsOf(text) {
      if (!text) return [];
      const [floors, mode] = text.split('|').map((s) => s.trim());
      if (mode && (mode === 'light') !== light) return [];
      return floors.split(',').flatMap((part) => { const [floor, ...names] = part.trim().split(' '); return names.flatMap((n) => (n === 'all' ? SURFACES : [n]).map((g) => [parseFloat(floor), g])); });
    }

    for (const [name, dark, day, floor] of RECIPE.rows) {
      const rule = other[name] || (light ? day : dark), floors = floorsOf(floor);
      if (name === 'accent') accent();
      else if (rule.startsWith('= ')) { const [source, alpha] = cut(rule.slice(2)); colours[name] = alpha ? [colours[source][0], parseFloat(alpha)] : colours[source]; }
      else if (rule.startsWith('label ')) colours[name] = [label(rule.split(' ').slice(1)), 1];
      else if (rule.startsWith('cat ')) colours[name] = [solve(light ? 0.50 : 0.78, 0.125, String(chart(parseInt(rule.slice(4), 10))), floors), 1];
      else if (/^[.\d]+\+? [nb.\d]+ [\w.]+( \/ [.\d]+)?$/.test(rule)) {
        const [look, alpha] = rule.split(' / '), [l, c, h] = look.split(' ');
        colours[name] = [solve(lightOf(l), chromaOf(c, h), h, floors), alpha ? parseFloat(alpha) : 1];
      } else if (!colours[name]) { css[name] = rule.replace(/\{([^}]*)\}/g, fill); continue; }
      css[name] = write(colours[name]);
    }
    RECIPE.not_tokens.forEach((n) => { delete css[n]; });
    return Object.assign(css, RECIPE.corners[corners]);
  }

  function colourTheme(brand, { name = 'Brand', second = null, black = false, corners = 'normal' } = {}) {
    const slug = name.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '') || 'brand';
    return ['dark', 'light'].map((ground) => {
      const light = ground === 'light', tokens = make(parse(brand), light, second ? parse(second) : null, black, corners);
      return { slug: slug + (light ? '-light' : ''), name: name + (light ? ' Light' : ''), family: slug, ground: black && !light ? 'oled' : ground, themeColor: tokens['surface-0'], swatch: tokens.accent, tokens };
    });
  }
  colourTheme.own = (themes) => themes.map((it) => [it.slug, it.name, it.ground, it.themeColor, it.swatch, it.family].join('|')).join('; ');
  const block = (it) => `[data-palette="${it.slug}"] {\n  color-scheme: ${it.ground === 'light' ? 'light only' : 'dark'};\n${Object.entries(it.tokens).map(([k, v]) => `  --${k}: ${v};`).join('\n')}\n}`;
  colourTheme.css = (themes, brand, second) => [
    `/* ${themes[0].name}: made from ${brand}${second ? ' and ' + second : ''} by \`python -m forgeui theme\`. Load it after ui-theme.css.\n   data-own-themes: ${colourTheme.own(themes)} */`,
    ...themes.map(block)
  ].join('\n\n') + '\n';
  colourTheme.contrast = (a, b) => contrast(parse(a), parse(b));
  colourTheme.oklch = (text) => toOklch(parse(text));

  /* ---- The one on this device ---- */
  const from = () => (T.own() || {}).from || null;
  const START = () => ({ colour: T.theme().swatch, second: null, black: false, corners: 'normal' });

  function keepOwn(changes) {
    const next = { ...START(), ...from(), ...changes };
    const themes = colourTheme(next.colour, { name: 'Own', second: next.second, black: next.black, corners: next.corners });
    const names = { own: `${t('ownColour')} (${t('themeDark')})`, 'own-light': `${t('ownColour')} (${t('themeLight')})` };
    return T.own({ css: colourTheme.css(themes, next.colour, next.second), themes: themes.map(({ tokens, ...rest }) => ({ ...rest, name: names[rest.slug] })), from: next, version: RELEASE });
  }
  function chosen() {
    const now = T.chosen(), pair = T.system();
    return now === 'own' ? 'dark' : now === 'own-light' ? 'light' : now === 'auto' && pair.dark === 'own' && pair.light === 'own-light' ? 'auto' : null;
  }
  function use(way) {
    if (!way) way = chosen() || (T.chosen() === 'auto' ? 'auto' : T.theme(T.chosen()).ground === 'light' ? 'light' : 'dark');
    if (!T.own()) keepOwn({});
    if (way === 'auto') T.set('auto', { dark: 'own', light: 'own-light' }); else T.set(way === 'light' ? 'own-light' : 'own');
  }
  // Made by an older release: worked out again, so it has every token of this one.
  if (from() && T.own().version !== RELEASE) keepOwn({});

  /* ---- Its settings ---- */
  let count = 0;
  function ownColour(host, { onChange = null } = {}) {
    if (host.__uiColour) host.__uiColour.destroy();
    const id = 'ui-colour-' + (++count);
    const change = (changes) => { keepOwn(changes); if (!chosen()) use(); mark(); if (onChange) onChange(from()); };
    let marks = [];

    function row(word, control, note) {
      const label = `${id}-${word}`;
      control.setAttribute('aria-labelledby', label);
      return node('div', { class: 'ui-setting' }, node('div', { class: 'ui-setting__text' }, node('div', { class: 'ui-setting__label' }, node('span', { id: label, text: t(word, host) })), note && node('p', { class: 'ui-setting__desc', text: t(note, host) })),
        node('div', { class: 'ui-setting__control ui-colour__control' }, control));
    }
    function colour(key) {
      const pick = node('input', { type: 'color', class: 'ui-colour__pick', 'aria-label': t('ownPick', host), on: { input: () => change({ [key]: pick.value }) } });
      const code = node('input', { class: 'ui-input ui-colour__code', spellcheck: 'false', autocomplete: 'off', maxlength: '7', 'aria-label': t('ownCode', host), on: { change: () => {
        const text = code.value.trim();
        if (/^#?([0-9a-f]{3}|[0-9a-f]{6})$/i.test(text)) change({ [key]: '#' + (text.replace('#', '').length === 3 ? [...text.replace('#', '')].map((c) => c + c).join('') : text.replace('#', '')).toLowerCase() }); else mark();
      } } });
      const clear = key === 'second' ? node('button', { type: 'button', class: 'ui-btn ui-btn--ghost ui-btn--sm', text: t('clear', host), on: { click: () => change({ second: null }) } }) : null;
      marks.push((now) => {
        const own = now[key];
        pick.value = own || (T.own() ? /--accent-2: (#\w+)/.exec(T.own().css)[1] : now.colour);
        code.value = own || '';
        if (clear) clear.hidden = !own;
      });
      return node('div', { class: 'ui-colour__field', role: 'group' }, pick, code, clear);
    }
    function either(choices, read, write) {
      const buttons = choices.map(([value, word]) => node('button', { type: 'button', text: t(word, host), on: { click: () => write(value) } }));
      marks.push((now) => buttons.forEach((b, i) => b.setAttribute('aria-pressed', String(read(now) === choices[i][0]))));
      return node('div', { class: 'ui-segmented', role: 'group' }, buttons);
    }
    function black() {
      const box = node('input', { type: 'checkbox', role: 'switch', class: 'ui-switch', on: { change: () => change({ black: box.checked }) } });
      marks.push((now) => { box.checked = !!now.black; });
      return box;
    }

    function draw() {
      marks = [];
      const forget = node('button', { type: 'button', class: 'ui-btn ui-btn--ghost ui-btn--sm ui-colour__forget', text: t('ownForget', host), on: { click: () => { T.own(null); mark(); if (onChange) onChange(null); } } });
      marks.push(() => { forget.disabled = !T.own(); });
      host.replaceChildren(node('div', { class: 'ui-settings' },
        row('ownFirst', colour('colour')),
        row('ownSecond', colour('second'), 'ownSecondNote'),
        row('ownWhen', either([['dark', 'themeDark'], ['light', 'themeLight'], ['auto', 'matchSystem']], chosen, (way) => { use(way); mark(); if (onChange) onChange(from()); })),
        row('ownCorners', either([['sharp', 'ownSharp'], ['normal', 'comfortStandard'], ['soft', 'ownSoft']], (now) => now.corners, (corners) => change({ corners }))),
        row('ownBlack', black(), 'ownBlackNote')), forget);
      mark();
    }
    function mark() { const now = from() || START(); marks.forEach((f) => f(now)); }

    host.classList.add('ui-colour');
    draw();
    doc.addEventListener('ui-strings', draw);
    const off = T.onChange((e) => { if (!e.preview) mark(); });
    return (host.__uiColour = { node: host, destroy() { off(); doc.removeEventListener('ui-strings', draw); host.replaceChildren(); host.classList.remove('ui-colour'); host.__uiColour = null; } });
  }

  UI.colourTheme = colourTheme;
  UI.ownColour = Object.assign(ownColour, { make: keepOwn, use, chosen });
  UI.wire('[data-ui-colour]', (host) => { if (!host.__uiColour) ownColour(host); });
  // A gallery that was drawn before this file came gets its card now.
  doc.querySelectorAll('.ui-themes').forEach((host) => { if (host.__uiThemes) host.__uiThemes.update(); });
  UI.part('colour', /*@version*/'2.6.0', true);
})(window);
