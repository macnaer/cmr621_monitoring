# Runbook template

The skeleton of a `docs/runbooks/*.html` page. Copy
`docs/runbooks/sw3.academy-memory-usage.html` and replace the content; keep
the class names, they are the contract with `t2.css`.

## File skeleton

```html
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Runbook // <CHECK> on <HOST> // CMR621</title>
<meta name="description" content="Operator runbook for the <CHECK> alert on <HOST> (<ADDRESS>).">
<link rel="stylesheet" href="t2.css">
</head>
<body>
<div class="t2-scanlines" aria-hidden="true"></div>

<main class="t2-shell">

  <header class="t2-hud">
    <div class="t2-hud__bar">
      <span class="t2-hud__brand">SKYNET <strong>//</strong> NOC DIAGNOSTIC LINK</span>
      <span class="t2-hud__signal"><span class="t2-pip" aria-hidden="true"></span> telemetry live</span>
      <span>node cmr621 &middot; omd demo</span>
    </div>
    <p class="t2-kicker">Runbook &middot; service alert</p>
    <h1 class="t2-title">Memory usage<span class="t2-cursor" aria-hidden="true">_</span></h1>
    <p class="t2-subtitle"><HOST> &middot; <ADDRESS> &middot; <DEVICE CLASS></p>
    <dl class="t2-meta"> ... </dl>
  </header>

  <section class="t2-panel" aria-labelledby="signal">
    <h2 class="t2-panel__title" id="signal"><span class="t2-panel__index">01</span> Signal</h2>
    ...
  </section>

  <footer class="t2-footer">
    <span><strong>File</strong> docs/runbooks/<HOST>-<CHECK>.html</span>
    <span><strong>Alert captured</strong> <DATE></span>
    <span><strong>Theme</strong> t2.css</span>
  </footer>

</main>
</body>
</html>
```

## The sections

| Index | Section | Content |
| --- | --- | --- |
| 01 | Signal | The plugin output verbatim, then the value by value verdict, then what raises the state |
| 02 | What the check measures | Plugin and protocol, MIB or API, thresholds, intervals, source files |
| 03 | Triage | Numbered steps, each with the place it runs and the commands |
| 04 | Remediation | One subsection per scenario, mitigation separated from fix, the hard limits callout |
| 05 | Escalation | Who acts on which trigger |
| 06 | Verification and closure | Recheck, expected recovery, observation window |
| 07 | References | Links to the repository documentation and the inventory entry |

## The metadata strip

Eight `t2-meta__item` entries: host, address, service, current state, duration,
thresholds, check command, contact. Wrap the state in
`<span class="t2-state t2-state--warning">` (or `--critical`, `--ok`,
`--unknown`). Long tokens such as the command name get `<wbr>` between the
underscore separated parts, otherwise they break mid word on a phone.

## Rules of the content

- The plugin output block is `<pre class="t2-output">` with the
  `t2-output__tag` label; keep the text byte for byte as the plugin printed
  it.
- Commands use `<pre class="t2-code"><code>...</code></pre>`. Escape `<`, `>`
  and `&` inside the code block.
- Inline names use `<code class="t2-inline">`.
- A warning callout is `<div class="t2-callout t2-callout--danger">` with a
  `t2-callout__tag` label.
- Tables use `t2-table`; the first row is a `<thead>` with `<th scope="col">`.
- Every command states where it runs: the monitoring VM, the OMD container or
  the device CLI.
