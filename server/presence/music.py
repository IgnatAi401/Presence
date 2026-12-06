"""歌曲归一：AIMP 和 Apple Music 对同一首歌的写法不同，统计时合成同一首。

两边的常见差异：
- 合作歌手：AIMP 写成 “A/B - 歌名”，Apple Music 写成 “B & A - 歌名” 或 “A - 歌名 (feat. B)”，顺序也可能不同
- 大小写、全角半角
- 版本后缀：(Radio Edit)、(Original Mix)、(Extended Mix)、(完整版) 等

规则：歌名去掉 feat 和上面这类版本后缀后相同（Remix 保留，算另一首），并且至少有一位相同的歌手（含 feat 的），
就算同一首。规则合不了的（译名、艺名不同），在 rules.yaml 的 music_aliases 里手动指定。
原始记录不改，只在统计时分组。
"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from collections.abc import Iterable

# 多位歌手之间的分隔符
_ARTIST_SEP = re.compile(r"\s*(?:/|、|,|，|;|；|&|×|\s+x\s+|\s+(?:feat|ft)\.?\s+|\s+with\s+)\s*", re.I)
# 括号里含这些词的整段去掉
_VERSION_WORDS = (
    r"feat\.?\s|ft\.\s|with\s|radio\s+edit|single\s+version|album\s+version|original\s+mix|extended|mixed|"
    r"remaster|explicit\s+version|完整版|live\s+version"
)
_BRACKET_SUFFIX = re.compile(rf"\s*[(\[【][^)\]】]*?(?:{_VERSION_WORDS})[^)\]】]*[)\]】]", re.I)
# “歌名 - Radio Edit”“歌名 feat. B” 这类不带括号的写法
_DASH_SUFFIX = re.compile(rf"\s+-\s+(?:{_VERSION_WORDS}).*$", re.I)
_BARE_FEAT = re.compile(r"\s+(?:feat|ft)\.?\s+(.*)$", re.I)
_FEAT_IN_BRACKET = re.compile(r"[(\[【]\s*(?:feat\.?|ft\.|with)\s+([^)\]】]+)[)\]】]", re.I)


def _nfkc(s: str | None) -> str:
    return unicodedata.normalize("NFKC", s or "").strip()


def _clean(s: str) -> str:
    s = re.sub(r"[\[【]", "(", s)
    s = re.sub(r"[\]】]", ")", s)
    s = re.sub(r"\s*\(\s*", " (", s)
    s = re.sub(r"\s*\)\s*", ") ", s)
    return re.sub(r"\s+", " ", s.casefold()).strip()


def _names(s: str) -> list[str]:
    return [n for part in _ARTIST_SEP.split(s) if (n := _clean(part))]


def norm_artist(artist: str | None) -> str:
    """第一位歌手，统一大小写和全角半角。"""
    names = _names(_nfkc(artist))
    return names[0] if names else ""


def norm_title(title: str | None) -> str:
    """去掉 feat 和版本后缀的歌名。"""
    s = _nfkc(title)
    t = _BRACKET_SUFFIX.sub("", s)
    t = _DASH_SUFFIX.sub("", t)
    t = _BARE_FEAT.sub("", t)
    return _clean(t) or _clean(s)  # 整个歌名都被当成后缀时保留原样


def feat_artists(title: str | None) -> list[str]:
    """歌名里写的合作歌手：“(feat. A & B)”“歌名 feat. A”。"""
    s = _nfkc(title)
    found = [m.group(1) for m in _FEAT_IN_BRACKET.finditer(s)]
    if m := _BARE_FEAT.search(_BRACKET_SUFFIX.sub("", s)):
        found.append(m.group(1))
    return [n for f in found for n in _names(f)]


def split_song(text: str) -> tuple[str, str]:
    """把 rules.yaml 里写的 “歌手 - 歌名” 拆开；没有 “ - ” 时整段是歌名。"""
    artist, sep, title = text.partition(" - ")
    return (artist, title) if sep else ("", text)


class MusicKeys:
    """按规则和别名表判断哪些记录是同一首歌。"""

    def __init__(self, artists: dict[str, str] | None = None, songs: dict[str, str] | None = None):
        # 别名两边都先归一，配置里大小写、feat 写法随意
        self.artists = {_clean(_nfkc(k)): _clean(_nfkc(v)) for k, v in (artists or {}).items()}
        self.songs: dict[str, tuple[str, str]] = {}
        for k, v in (songs or {}).items():
            a, t = split_song(v)
            self.songs[self._plain_key(*split_song(k))] = (self._artist(norm_artist(a)), norm_title(t))

    def _artist(self, name: str) -> str:
        return self.artists.get(name, name)

    def _plain_key(self, artist: str | None, title: str | None) -> str:
        a, t = self._artist(norm_artist(artist)), norm_title(title)
        return f"{a} - {t}" if a else t

    def parts(self, artist: str | None, title: str | None) -> tuple[str, frozenset[str], str]:
        """(归一后的歌名, 全部歌手, 首位歌手)。"""
        if alias := self.songs.get(self._plain_key(artist, title)):
            return alias[1], frozenset([alias[0]] if alias[0] else []), alias[0]
        names = [self._artist(n) for n in _names(_nfkc(artist)) + feat_artists(title)]
        return norm_title(title), frozenset(names), names[0] if names else ""

    def key(self, artist: str | None, title: str | None) -> str:
        """单条记录的 key：首位歌手 - 归一后的歌名。"""
        t, _, first = self.parts(artist, title)
        return f"{first} - {t}" if first else t

    def group(self, songs: Iterable[tuple[str | None, str | None]]) -> list[str]:
        """给每条 (歌手, 歌名) 分配统计 key：歌名相同且有共同歌手的合成一组。

        同一组用其中出现最多的 key；没有歌手的只和同名、同样没有歌手的合并。
        """
        items = [self.parts(a, t) for a, t in songs]
        parent = list(range(len(items)))

        def find(i: int) -> int:
            while parent[i] != i:
                parent[i] = parent[parent[i]]
                i = parent[i]
            return i

        owner: dict[tuple[str, str], int] = {}  # (歌名, 歌手) → 最先出现的那条
        for i, (title, artists, _) in enumerate(items):
            for name in artists or {""}:
                j = owner.setdefault((title, name), i)
                parent[find(i)] = find(j)
        keys = [f"{first} - {t}" if first else t for t, _, first in items]
        votes: dict[int, Counter[str]] = {}
        for i, k in enumerate(keys):
            votes.setdefault(find(i), Counter())[k] += 1
        best = {root: c.most_common(1)[0][0] for root, c in votes.items()}
        return [best[find(i)] for i in range(len(items))]
