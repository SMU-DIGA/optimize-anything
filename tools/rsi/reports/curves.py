"""Common accessible line charts and a downloadable SVG sheet."""
from html import escape
from math import log

COLORS = ('#ae5819', '#006950', '#4665ab')


def plot(title, axis, xs, ys, series, *, log_x=False, log_y=False):
    """Keep coincident values visible with nested markers and dashed lines."""
    def scale(v, ticks, logarithmic):
        transform = log if logarithmic else float
        a, b = transform(ticks[0]), transform(ticks[-1])
        return (transform(v)-a)/(b-a)

    def x(v):
        return 44 + 372*scale(v, xs, log_x)

    def y(v):
        return 182 - 158*scale(v, ys, log_y)

    svg = [f'<svg role="img" viewBox="0 0 446 232" aria-label="{escape(title)}">']
    for tick in ys:
        svg.append(f'<path d="M44 {y(tick):.1f}h372" stroke="#dae4e1"/>'
                   f'<text x="33" y="{y(tick)+5:.1f}" text-anchor="end">{tick}</text>')
    for tick in xs:
        svg.append(f'<text x="{x(tick):.1f}" y="205" text-anchor="middle">{tick}</text>')
    svg.append(f'<text x="230" y="229" text-anchor="middle">{axis}</text>')
    legend = []
    for i, (name, values) in enumerate(series):
        color = COLORS[i]
        legend.append(f'<span style="--series:{color}">{("○", "●", "◇")[i]} {name}</span>')
        points = []
        for tick, value in zip(xs, values, strict=True):
            if not ys[0] <= value <= ys[-1]:
                raise ValueError(f'Off-scale value {value} on {title}')
            points.append(f'{x(tick):.2f},{y(value):.2f}')
        dash = ('', '8 4', '2 5')[i]
        svg.append(f'<g stroke="{color}" fill="none"><polyline points="{" ".join(points)}" '
                   f'stroke-width="2.5" stroke-dasharray="{dash}"/>')
        for tick, value in zip(xs, values):
            shape = ('<circle r="6" stroke-width="2"/>', '<circle r="3.7" fill="currentColor"/>',
                     '<path d="M0 -9 9 0 0 9 -9 0Z" stroke-width="1.8"/>')[i]
            svg.append(f'<g transform="translate({x(tick):.2f} {y(value):.2f})" color="{color}">'
                       f'<title>{name} · {tick} → {value:g}</title>{shape}</g>')
        svg.append('</g>')
    image = ''.join(svg) + '</svg>'
    figure = (f'<figure><figcaption>{title}</figcaption><div class="sweep-key">{"".join(legend)}</div>'
              f'{image}</figure>')
    return figure, title, [name for name, _ in series], image


def sheet(heading, note, pairs):
    height = 184 + len(pairs)*366
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1080 {height}" width="1080" height="{height}" '
        'font-family="system-ui, sans-serif" fill="#123832" font-size="15" role="img" aria-labelledby="heading">',
        f'<title id="heading">{heading}</title>',
        f'<rect width="1080" height="{height}" fill="#f6f9f7"/>',
        '<rect width="1080" height="150" fill="#0d3934"/>',
        '<text x="36" y="38" font-size="17" fill="#a8eaca" letter-spacing="2">OPTIMIZE ANYTHING  /  RSI</text>',
        f'<text x="36" y="84" font-size="32" font-weight="700" fill="white">{heading}</text>',
        f'<text x="36" y="122" fill="#daeee8" font-size="17">{note}</text>']
    for i, (label, title, charts) in enumerate(pairs):
        parts.extend([f'<g transform="translate(0 {i*366+154})">',
                      f'<text x="36" y="36" font-size="21" font-weight="650">{i+1:02d}   {label} · {title}</text>'])
        for col, (_, caption, names, image) in enumerate(charts):
            parts.extend([f'<g transform="translate({30 + 518*col} 52)">',
                          '<rect width="500" height="307" fill="white" rx="12" stroke="#d0ded9"/>',
                          f'<text x="20" y="30" font-size="18" font-weight="600">{caption}</text>'])
            for j, name in enumerate(names):
                symbol = ('○', '●', '◇')[j]
                parts.append(f'<text x="{20+(155 if len(names)==3 else 210)*j}" y="54" '
                             f'fill="{COLORS[j]}" font-weight="600">{symbol}  {name}</text>')
            parts.append(image.replace('<svg ', '<svg x="22" y="62" width="456" height="237" ', 1))
            parts.append('</g>')
        parts.append('</g>')
    return '\n'.join([*parts, '</svg>', ''])
