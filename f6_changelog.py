import curses
from version import APP_NAME, __version__
import header as _header

TITLE = "Changelog"

from core.changelog import ENTRIES  # noqa: E402  (données partagées avec la GUI)


def run(stdscr, colors):
    curses.curs_set(0)
    h, w = stdscr.getmaxyx()
    stdscr.clear()
    hh = _header.draw_sub_header(stdscr, colors, TITLE)
    _header.draw_footer(stdscr, colors)

    row = hh + 1

    for version, subtitle, items in ENTRIES:
        try:
            stdscr.addstr(row, 4, version, colors["key"])
            stdscr.addstr(row, 4 + len(version) + 2, subtitle, colors["normal"])
        except curses.error:
            pass
        row += 2

        for item in items:
            if row >= h - 3:
                break
            try:
                stdscr.addstr(row, 8, f"•  {item}", colors["normal"])
            except curses.error:
                pass
            row += 1
        row += 1

    help_text = "  Appuyez sur une touche pour revenir au menu…  "
    try:
        stdscr.addstr(h - 2, 0, help_text[:w].ljust(w - 1), colors["help"])
    except curses.error:
        pass

    stdscr.refresh()
    stdscr.getch()
