"""Changelog (menu Aide) : core/changelog.py rendu en HTML."""

from html import escape

from PySide6.QtWidgets import QTextBrowser

from core.changelog import ENTRIES


def to_html(entries):
    """
    Les lignes sont coupées à la main pour le terminal : on les recolle en
    paragraphes. « [Section] titre » ouvre une section ; une ligne qui suit une
    phrase terminée (. : ;) ou qui commence par « - » passe à la ligne.
    """
    out = []
    for version, subtitle, lines in entries:
        out.append(f"<h2>{escape(version)} <small style='font-weight:normal'>"
                   f"{escape(subtitle)}</small></h2>")
        para, prev = [], ""
        for raw in lines + [""]:
            line = raw.strip()
            if not line or line.startswith('['):
                if para:
                    out.append(f"<p style='margin-left:16px'>{''.join(para)}</p>")
                    para, prev = [], ""
                if line:
                    label, _, rest = line.partition(']')
                    out.append(f"<p style='margin-bottom:0'><b>{escape(label)}]</b>"
                               f"{escape(rest)}</p>")
                continue
            if para:
                para.append("<br>" if prev.endswith(('.', ':', ';')) or line.startswith('- ') else " ")
            para.append(escape(line))
            prev = line
    return "\n".join(out)


class ChangelogPage(QTextBrowser):
    def __init__(self):
        super().__init__()
        self.setOpenExternalLinks(True)
        self.setHtml(to_html(ENTRIES))
