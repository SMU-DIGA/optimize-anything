//! Small, scrollback-friendly terminal layouts. All input is plain text;
//! styling is added only after measuring and wrapping its display cells.

use unicode_width::UnicodeWidthStr;

const CYAN: &str = "38;5;80";
const SLATE: &str = "38;5;245";

/// A rounded panel with a one-cell left margin and a spare terminal column.
pub fn panel(
    width: usize,
    color: bool,
    accent: &str,
    title: &str,
    lines: &[String],
) -> Vec<String> {
    panel_styled(width, color, accent, title, lines, false)
}

fn panel_styled(
    width: usize,
    color: bool,
    accent: &str,
    title: &str,
    lines: &[String],
    metric: bool,
) -> Vec<String> {
    let outer = outer_width(width);
    if outer < 6 {
        return Vec::new();
    }
    let inner = outer - 4;
    let border = |left: char, right: char| {
        format!(
            " {}",
            paint(
                color,
                accent,
                &format!("{left}{}{right}", "─".repeat(outer - 2))
            )
        )
    };
    let mut output = vec![border('╭', '╮')];
    for (bold, text) in
        std::iter::once((true, title)).chain(lines.iter().map(|line| (false, line.as_str())))
    {
        for line in wrap(text, inner) {
            let padded = pad(&line, inner);
            output.push(format!(
                " {} {} {}",
                paint(color, accent, "│"),
                if metric && bold {
                    paint(color, SLATE, &padded)
                } else if bold || metric {
                    paint(color, &format!("1;{accent}"), &padded)
                } else {
                    padded
                },
                paint(color, accent, "│")
            ));
        }
    }
    output.push(border('╰', '╯'));
    output
}

/// A table that preserves complete cell values, stacking labeled entries in
/// narrow terminals or when the number of columns makes a table unreadable.
pub fn table(width: usize, color: bool, headers: &[&str], rows: &[Vec<String>]) -> Vec<String> {
    let count = headers
        .len()
        .max(rows.iter().map(Vec::len).max().unwrap_or(0));
    if count == 0 || outer_width(width) < 6 {
        return Vec::new();
    }
    let labels: Vec<String> = (0..count)
        .map(|index| {
            headers
                .get(index)
                .map(|label| clean(label))
                .unwrap_or_else(|| format!("字段 {}", index + 1))
        })
        .collect();
    let outer = outer_width(width);
    if width < 60 || outer < count.saturating_mul(11).saturating_add(1) {
        if rows.is_empty() {
            return panel(width, color, CYAN, "", &[labels.join(" · ")]);
        }
        return rows
            .iter()
            .enumerate()
            .flat_map(|(index, row)| {
                let lines = labels
                    .iter()
                    .enumerate()
                    .map(|(column, label)| {
                        format!(
                            "{label}  {}",
                            row.get(column).map(String::as_str).unwrap_or("—")
                        )
                    })
                    .collect::<Vec<_>>();
                panel(width, color, SLATE, &format!("{:02}", index + 1), &lines)
            })
            .collect();
    }
    let available = outer - count * 3 - 1;
    let desired: Vec<usize> = (0..count)
        .map(|column| {
            std::iter::once(labels[column].as_str())
                .chain(
                    rows.iter()
                        .filter_map(|row| row.get(column).map(String::as_str)),
                )
                .map(|text| display_width(&clean(text)))
                .max()
                .unwrap_or(1)
                .max(2)
        })
        .collect();
    let mut widths = vec![2; count];
    let mut remaining = available - count * 2;
    while remaining > 0 {
        let mut changed = false;
        for (index, width) in widths.iter_mut().enumerate() {
            if remaining > 0 && *width < desired[index] {
                *width += 1;
                remaining -= 1;
                changed = true;
            }
        }
        if !changed {
            break;
        }
    }
    // Give every table the same outer alignment as its surrounding panels.
    for index in 0..remaining {
        widths[index % count] += 1;
    }
    let rule = |left: char, middle: char, right: char| {
        let parts = widths
            .iter()
            .map(|width| "─".repeat(width + 2))
            .collect::<Vec<_>>();
        format!(
            " {}",
            paint(
                color,
                SLATE,
                &format!("{left}{}{right}", parts.join(&middle.to_string()))
            )
        )
    };
    let render_row = |cells: &[String], header: bool| {
        let wrapped: Vec<Vec<String>> = widths
            .iter()
            .enumerate()
            .map(|(index, width)| wrap(cells.get(index).map(String::as_str).unwrap_or("—"), *width))
            .collect();
        let height = wrapped.iter().map(Vec::len).max().unwrap_or(1);
        (0..height)
            .map(|line| {
                let mut rendered = format!(" {}", paint(color, SLATE, "│"));
                for (index, column) in wrapped.iter().enumerate() {
                    let text = pad(
                        column.get(line).map(String::as_str).unwrap_or(""),
                        widths[index],
                    );
                    rendered.push(' ');
                    rendered.push_str(&if header {
                        paint(color, &format!("1;{CYAN}"), &text)
                    } else {
                        text
                    });
                    rendered.push(' ');
                    rendered.push_str(&paint(color, SLATE, "│"));
                }
                rendered
            })
            .collect::<Vec<_>>()
    };
    let mut output = vec![rule('╭', '┬', '╮')];
    output.extend(render_row(&labels, true));
    output.push(rule('├', '┼', '┤'));
    for row in rows {
        output.extend(render_row(row, false));
    }
    output.push(rule('╰', '┴', '╯'));
    output
}

/// Metric tiles: `(label, value, accent)`. Columns are at least 22 cells wide;
/// tiles stack when there is insufficient room and never truncate values.
pub fn tiles(width: usize, color: bool, items: &[(&str, String, &str)]) -> Vec<String> {
    let available = outer_width(width);
    if available < 6 || items.is_empty() {
        return Vec::new();
    }
    let columns = if available >= 70 && items.len() >= 3 {
        3
    } else if available >= 46 && items.len() >= 2 {
        2
    } else {
        1
    };
    let tile_width = (available - (columns - 1) * 2) / columns;
    let mut output = Vec::new();
    for row in items.chunks(columns) {
        let mut rendered: Vec<Vec<String>> = row
            .iter()
            .map(|(label, value, accent)| {
                panel_styled(
                    tile_width + 2,
                    color,
                    accent,
                    label,
                    std::slice::from_ref(value),
                    true,
                )
            })
            .collect();
        let height = rendered.iter().map(Vec::len).max().unwrap_or(0);
        for (index, tile) in rendered.iter_mut().enumerate() {
            let blank = format!(
                " {} {} {}",
                paint(color, row[index].2, "│"),
                " ".repeat(tile_width - 4),
                paint(color, row[index].2, "│")
            );
            while tile.len() < height {
                tile.insert(tile.len() - 1, blank.clone());
            }
        }
        for line in 0..height {
            output.push(format!(
                " {}",
                rendered
                    .iter()
                    .map(|tile| &tile[line][1..])
                    .collect::<Vec<_>>()
                    .join("  ")
            ));
        }
    }
    output
}

fn outer_width(width: usize) -> usize {
    width.saturating_sub(2).min(100)
}

fn clean(text: &str) -> String {
    text.chars().filter_map(|character| {
        if matches!(character, '\n' | '\r' | '\t') { Some(' ') }
        else if character.is_control()
            || matches!(character, '\u{202a}'..='\u{202e}' | '\u{2066}'..='\u{2069}' | '\u{200e}' | '\u{200f}') { None }
        else { Some(character) }
    }).collect()
}

fn paint(color: bool, accent: &str, text: &str) -> String {
    let text = clean(text);
    if color {
        let accent = if accent
            .bytes()
            .all(|byte| byte.is_ascii_digit() || byte == b';')
        {
            accent
        } else {
            CYAN
        };
        format!("\x1b[{accent}m{text}\x1b[0m")
    } else {
        text
    }
}

fn display_width(text: &str) -> usize {
    UnicodeWidthStr::width(text)
}

fn pad(text: &str, width: usize) -> String {
    format!(
        "{text}{}",
        " ".repeat(width.saturating_sub(display_width(text)))
    )
}

fn wrap(text: &str, width: usize) -> Vec<String> {
    let text = clean(text);
    let mut output = Vec::new();
    let mut line = String::new();
    for character in text.chars() {
        let mut candidate = line.clone();
        candidate.push(character);
        if display_width(&candidate) > width && !line.is_empty() {
            output.push(std::mem::take(&mut line));
        }
        line.push(character);
    }
    output.push(line);
    output
}

#[cfg(test)]
mod tests {
    use super::*;

    fn plain(text: &str) -> String {
        let mut output = String::new();
        let mut escape = false;
        for character in text.chars() {
            if character == '\x1b' {
                escape = true;
            } else if escape {
                if character == 'm' {
                    escape = false;
                }
            } else {
                output.push(character);
            }
        }
        output
    }

    fn assert_width(lines: &[String], width: usize, color: bool) {
        assert!(!lines.is_empty());
        for line in lines {
            assert!(
                display_width(&plain(line)) < width,
                "{width} columns: {line:?}"
            );
            if !color {
                assert!(!line.contains('\x1b'));
            }
        }
    }

    #[test]
    fn chinese_layouts_fit_narrow_and_wide_terminals_without_color() {
        for width in [12, 24, 40, 80, 120] {
            for color in [false, true] {
                let values = vec![
                    "甲产品的每日产量为 12345/67 吨".into(),
                    "设备运行时间".into(),
                ];
                assert_width(
                    &panel(width, color, CYAN, "优化方案与资源", &values),
                    width,
                    color,
                );
                assert_width(
                    &table(width, color, &["决策变量", "精确值"], &[values]),
                    width,
                    color,
                );
                assert_width(
                    &tiles(
                        width,
                        color,
                        &[
                            ("目标值", "12345/67 元".into(), CYAN),
                            ("检查通过", "18 项".into(), SLATE),
                            ("最优方案", "已独立核验".into(), CYAN),
                        ],
                    ),
                    width,
                    color,
                );
            }
        }
    }

    #[test]
    fn long_values_are_preserved_and_external_controls_are_removed() {
        let value = "中文甲乙丙丁1234567890".repeat(8);
        for width in [12, 40, 80, 120] {
            let lines = table(
                width,
                false,
                &["名", "值"],
                &[vec!["甲\x1b\u{202e}\t".into(), value.clone()]],
            );
            assert_width(&lines, width, false);
            let flattened: String = lines
                .join("")
                .chars()
                .filter(|character| character.is_alphanumeric())
                .collect();
            assert!(flattened.contains(&value));
            assert!(!lines.join("").contains('\u{202e}'));
        }
        let lines = panel(
            40,
            true,
            "31m\x1b[2J",
            "标题\x07\u{2066}",
            &["内容\r\n\t".into()],
        );
        assert!(!lines.join("").contains("\x1b[2J"));
        assert!(!lines.join("").contains('\x07'));
        assert!(!lines.join("").contains('\u{2066}'));
    }

    #[test]
    fn uneven_tiles_share_borders_and_tables_preserve_extra_cells() {
        let tiles = tiles(
            80,
            false,
            &[
                ("目标", "12".into(), CYAN),
                ("很长的标签".repeat(8).as_str(), "3".into(), CYAN),
            ],
        );
        assert_width(&tiles, 80, false);
        let widths: Vec<_> = tiles.iter().map(|line| display_width(line)).collect();
        assert!(widths.iter().all(|width| *width == widths[0]));
        let table = table(
            80,
            false,
            &["名称"],
            &[vec!["甲".into(), "额外数据".into()]],
        );
        assert!(table.join("").contains("额外数据"));
        assert!(table.join("").contains("字段 2"));
    }
}
