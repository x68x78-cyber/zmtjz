#!/usr/bin/env python3
import json, re, pathlib

root = pathlib.Path(__file__).resolve().parent
html = (root / 'index.html').read_text(encoding='utf-8')

style_m = re.search(r'<style>(.*?)</style>', html, re.DOTALL)
body_m = re.search(r'<body>(.*?)<script>', html, re.DOTALL)
script_m = re.search(r"<script>\s*\(function\(\)\s*\{\s*'use strict';(.*?)\}\)\(\);\s*</script>", html, re.DOTALL)

if not style_m or not body_m or not script_m:
    raise SystemExit('Failed to parse index.html')

css = style_m.group(1).strip()
body = body_m.group(1).strip()
script = script_m.group(1).strip()

def scope_css(css, scope='.mm-root'):
    css = re.sub(r':root\b', scope, css)
    # prefix keyframes
    keyframes = []
    def kf_repl(m):
        name = m.group(1)
        new_name = 'mm-' + name
        keyframes.append((name, new_name))
        return m.group(0).replace(name, new_name, 1)
    css = re.sub(r'@keyframes\s+([a-zA-Z0-9_-]+)', kf_repl, css)
    for old, new in keyframes:
        css = re.sub(r'\banimation(?:-name)?\s*:\s*([^;}]*)\b' + re.escape(old) + r'\b', lambda m, o=old, n=new: m.group(0).replace(o, n), css)

    out = []
    i = 0
    n = len(css)
    while i < n:
        if css[i].isspace():
            out.append(css[i]); i += 1; continue
        if css.startswith('/*', i):
            end = css.find('*/', i+2)
            end = n if end == -1 else end+2
            out.append(css[i:end]); i = end; continue
        if css[i] == '@':
            j = i
            depth = 0
            in_str = None
            while j < n:
                ch = css[j]
                if in_str:
                    if ch == '\\': j += 2; continue
                    if ch == in_str: in_str = None
                    j += 1; continue
                if ch in '"\'': in_str = ch; j += 1; continue
                if ch == '{': depth += 1
                elif ch == '}':
                    depth -= 1
                    if depth == 0:
                        j += 1; break
                elif ch == ';' and depth == 0:
                    j += 1; break
                j += 1
            block = css[i:j]
            m = re.match(r'(@(?:media|supports|container|layer|scope|document|region)\b[^{]*)\{(.*)\}$', block, re.DOTALL)
            if m:
                head, inner = m.group(1), m.group(2)
                out.append(head + '{' + scope_css(inner, scope) + '}')
            else:
                out.append(block)
            i = j; continue
        j = i
        depth = 0
        in_str = None
        while j < n:
            ch = css[j]
            if in_str:
                if ch == '\\': j += 2; continue
                if ch == in_str: in_str = None
                j += 1; continue
            if ch in '"\'': in_str = ch; j += 1; continue
            if ch == '{': depth += 1
            elif ch == '}':
                depth -= 1
                if depth == 0:
                    j += 1; break
            j += 1
        rule = css[i:j]
        m = re.match(r'([^{]+)\{(.*)\}$', rule, re.DOTALL)
        if not m:
            out.append(rule); i = j; continue
        sel_text, body_text = m.group(1), m.group(2)
        parts = []
        cur = []
        depth2 = 0
        in_str2 = None
        for ch in sel_text:
            if in_str2:
                cur.append(ch)
                if ch == '\\':
                    pass
                elif ch == in_str2:
                    in_str2 = None
                continue
            if ch in '"\'': in_str2 = ch; cur.append(ch); continue
            if ch in '([': depth2 += 1
            elif ch in ')]': depth2 = max(0, depth2-1)
            if ch == ',' and depth2 == 0:
                parts.append(''.join(cur)); cur = []
            else:
                cur.append(ch)
        parts.append(''.join(cur))
        sels = []
        for sel in parts:
            s = sel.strip()
            if not s: continue
            if s.startswith(scope):
                sels.append(s); continue
            s2 = re.sub(r'\bhtml\b', scope, s)
            s2 = re.sub(r'\bbody\b', scope, s2)
            if s2 != s:
                if scope in s2:
                    sels.append(s2)
                else:
                    sels.append(scope + ' ' + s2)
                continue
            sels.append(scope + ' ' + s)
        out.append(','.join(sels) + '{' + body_text + '}')
        i = j
    return ''.join(out)

css = scope_css(css)
css = css.replace('.mm-root .mm-root', '.mm-root')

# Scope selectors in script to root
script = script.replace("var APP_ROOT = document;", "var APP_ROOT = __root;")
# Keep document as-is for event listeners and createElement (passed as arg)
# Avoid host body overflow locking inside desktop workbench
script = script.replace("document.body.style.overflow = 'hidden';", "/* host overflow */")
script = script.replace("document.body.style.overflow = '';", "/* host overflow */")

client = r'''window.__ModuleLoader__.load({
  id: 'media-matrix-workbench',
  factory: (require) => {
    const React = require('react')
    const h = React.createElement
    const { useEffect, useRef } = React

    const CSS = ''' + json.dumps(css) + r''';
    const HTML = ''' + json.dumps(body) + r''';
    const SCRIPT = ''' + json.dumps(script) + r''';

    let styleInjected = false
    function ensureStyle() {
      if (styleInjected) return
      styleInjected = true
      const style = document.createElement('style')
      style.id = 'mm-workbench-style'
      style.textContent = CSS
      document.head.appendChild(style)
    }

    function initApp(container) {
      ensureStyle()
      container.innerHTML = HTML
      const fn = new Function('__root', 'window', 'document', 'localStorage', 'navigator', 'FileReader', 'Blob', 'URL', 'setTimeout', 'clearTimeout', 'console', SCRIPT)
      try {
        fn(container, window, document, window.localStorage, window.navigator, window.FileReader, window.Blob, window.URL, window.setTimeout.bind(window), window.clearTimeout.bind(window), console)
      } catch (e) {
        console.error('[media-matrix-workbench] init error', e)
        container.innerHTML = '<div style="padding:20px;color:#d96c6c;font-size:14px">工作台加载失败：' + (e && e.message ? e.message : String(e)) + '</div>'
      }
    }

    function BusinessPanel() {
      const containerRef = useRef(null)
      const initialized = useRef(false)
      useEffect(() => {
        if (initialized.current) return
        initialized.current = true
        const container = containerRef.current
        if (!container) return
        initApp(container)
        return () => { initialized.current = false }
      }, [])
      return h('div', {
        ref: containerRef,
        className: 'mm-root',
        style: { flex: 1, display: 'flex', flexDirection: 'column', minHeight: 0, overflow: 'hidden', width: '100%', height: '100%', position: 'relative' }
      })
    }

    return {
      apply(ctx) {
        const workbenches = ctx.desktopWorkbenches
        return workbenches.register({
          title: '自媒体矩阵工作台',
          description: '统一管理多账号定位、发布排期、内容复用、数据记录与阶段复盘，本地保存。',
          panelTitle: '自媒体矩阵工作台',
          audience: '同时运营多个内容账号的创作者和团队',
          customFrame: true,
          headerLayout: 'compact',
        }, BusinessPanel)
      },
      inject: ['desktopWorkbenches']
    }
  }
})
'''

(root / 'lib').mkdir(exist_ok=True)
(root / 'lib' / 'client.js').write_text(client, encoding='utf-8')
print('ok', len(client))
