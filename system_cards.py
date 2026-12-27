"""Common in-memory records for read-only Windows checks."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Cards:
    rows: tuple
    partial: bool


def card(identity,title,tag,subtitle,group,glyph,reason,fields,copy="",categories=(),extra="",
         *,localize=False,links=()):
    keywords=" ".join((identity,title,subtitle,tag,extra,*(str(v) for _,v,_ in fields)))
    return dict(id=identity,title=title,tag=tag,subtitle=subtitle,group=group,glyph=glyph,icon="",reason=reason,
                fields=tuple(fields),copy=copy,categories=categories,keywords=keywords,localizeTitle=localize,
                links=tuple(dict(title=label,target=target) for label,target in links))


def present(snapshot,supplement):
    return list(snapshot.rows)


def detail(row,supplement):
    return row["fields"],row.get("links",())
