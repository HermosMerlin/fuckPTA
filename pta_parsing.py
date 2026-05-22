"""Offline PTA page snapshot parsing and result normalization."""

from __future__ import annotations

from dataclasses import dataclass, field
from html import unescape
from html.parser import HTMLParser
import re
from typing import Iterable
from urllib.parse import urljoin, urlparse

import config
from pta_models import (
    CapturedPageSnapshot,
    PageLink,
    ProblemContent,
    ProblemRow,
    ProblemSetCandidate,
    ProblemStatementSnapshot,
    ProblemTableSnapshot,
    ProblemTypeOption,
    ProblemSetPageSnapshot,
    SubmissionResultSnapshot,
    SubmissionVerdict,
)


BLOCK_TAGS = {
    "article",
    "aside",
    "blockquote",
    "br",
    "div",
    "dl",
    "dt",
    "dd",
    "fieldset",
    "figcaption",
    "figure",
    "footer",
    "form",
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
    "header",
    "hr",
    "li",
    "main",
    "nav",
    "ol",
    "p",
    "pre",
    "section",
    "table",
    "tbody",
    "td",
    "th",
    "tr",
    "ul",
}

PROBLEM_TEXT_TOKENS = (
    "sample input",
    "sample output",
    "example input",
    "example output",
    "输入样例",
    "输出样例",
    "样例输入",
    "样例输出",
    "constraints",
    "input",
    "output",
    "time limit",
    "memory limit",
    "题目描述",
    "输入格式",
    "输出格式",
    "约束",
    "时限",
    "内存",
)

_METADATA_PASTED_JUNK_RE = re.compile(
    r"\s*[（(【\[]\s*(?:pasted|粘贴|已粘贴)\s*~?\s*\d*\s*(?:lines?|行)?\s*[）)】\]]\s*",
    re.IGNORECASE,
)

_METADATA_NOISE_RE = re.compile(
    r"\b(?:toggle\s+sidebar|active|history|pta|pintia|all\s*problem\s*sets?|problem\s*sets?|collect|favorite)\b|(?:题目集广场|全部题集|我的题集|收藏|返回|刷新)",
    re.IGNORECASE,
)


@dataclass(slots=True)
class HtmlNode:
    tag: str
    attrs: dict[str, str]
    parent: HtmlNode | None = None
    children: list[HtmlNode | str] = field(default_factory=list)

    def add_child(self, child: HtmlNode | str) -> None:
        self.children.append(child)

    def attr(self, name: str) -> str:
        return self.attrs.get(name, "")

    def class_value(self) -> str:
        return self.attr("class")

    def text_content(self) -> str:
        parts: list[str] = []
        _append_node_text(self, parts)
        return normalize_text("".join(parts))

    def iter_descendants(self) -> Iterable[HtmlNode]:
        for child in self.children:
            if isinstance(child, HtmlNode):
                yield child
                yield from child.iter_descendants()


class _TreeBuilder(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.root = HtmlNode(tag="document", attrs={})
        self._stack: list[HtmlNode] = [self.root]

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        node = HtmlNode(tag=tag.lower(), attrs={key: value or "" for key, value in attrs}, parent=self._stack[-1])
        self._stack[-1].add_child(node)
        self._stack.append(node)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        node = HtmlNode(tag=tag.lower(), attrs={key: value or "" for key, value in attrs}, parent=self._stack[-1])
        self._stack[-1].add_child(node)

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        while len(self._stack) > 1:
            node = self._stack.pop()
            if node.tag == tag:
                break

    def handle_data(self, data: str) -> None:
        if data:
            self._stack[-1].add_child(data)


def parse_html_document(html: str) -> HtmlNode:
    parser = _TreeBuilder()
    parser.feed(html or "")
    parser.close()
    return parser.root


def normalize_text(text: str) -> str:
    value = unescape((text or "").replace("\xa0", " "))
    value = value.replace("\r\n", "\n").replace("\r", "\n")
    value = re.sub(r"[ \t\f\v]+", " ", value)
    value = re.sub(r" *\n *", "\n", value)
    value = re.sub(r"\n{3,}", "\n\n", value)
    return value.strip()


def _clean_problem_set_metadata_text(text: str) -> str:
    cleaned = " ".join((text or "").split())
    if not cleaned:
        return ""
    for _ in range(4):
        updated = _METADATA_PASTED_JUNK_RE.sub(" ", cleaned)
        updated = _METADATA_NOISE_RE.sub(" ", updated)
        updated = re.sub(r"^[\s\-–—|/·•]+", "", updated).strip()
        updated = re.sub(r"[\s\-–—|/·•]+$", "", updated).strip()
        updated = re.sub(r"\s{2,}", " ", updated).strip()
        if updated == cleaned:
            break
        cleaned = updated
    return cleaned


def class_contains(node: HtmlNode, fragment: str) -> bool:
    value = node.class_value()
    return fragment in value if value else False


def attr_contains(node: HtmlNode, name: str, fragment: str) -> bool:
    value = node.attr(name)
    return fragment in value if value else False


def first_descendant(node: HtmlNode, predicate) -> HtmlNode | None:
    for child in node.iter_descendants():
        if predicate(child):
            return child
    return None


def all_descendants(node: HtmlNode, predicate) -> list[HtmlNode]:
    return [child for child in node.iter_descendants() if predicate(child)]


def iter_link_nodes(root: HtmlNode) -> Iterable[HtmlNode]:
    for node in root.iter_descendants():
        if node.tag == "a" and node.attr("href"):
            yield node
        elif node.attr("data-href"):
            yield node


def _append_node_text(node: HtmlNode, parts: list[str]) -> None:
    if node.tag == "br":
        parts.append("\n")
        return
    for child in node.children:
        if isinstance(child, str):
            parts.append(child)
            continue
        if child.tag in BLOCK_TAGS and parts and not parts[-1].endswith("\n"):
            parts.append("\n")
        _append_node_text(child, parts)
        if child.tag in BLOCK_TAGS and parts and not parts[-1].endswith("\n"):
            parts.append("\n")


class PTAPageParser:
    PROBLEM_SET_CONTEXT_TAGS = {"nav", "aside"}
    PROBLEM_SET_CONTEXT_CLASS_FRAGMENTS = (
        "menu",
        "nav",
        "sidebar",
        "drawer",
        "course",
        "class",
        "card",
    )
    PROBLEM_STATEMENT_MATCHERS = (
        lambda node: class_contains(node, "rendered-markdown"),
        lambda node: class_contains(node, "render-markdown"),
        lambda node: class_contains(node, "markdown-body"),
        lambda node: class_contains(node, "problem") and class_contains(node, "desc"),
        lambda node: class_contains(node, "description"),
        lambda node: node.tag == "article",
    )
    TITLE_MATCHERS = (
        lambda node: class_contains(node, "pc-text-raw") and "ellipsis" in node.class_value(),
        lambda node: node.tag == "h1",
        lambda node: class_contains(node, "title"),
        lambda node: class_contains(node, "ant-typography"),
    )
    RESULT_MATCHERS = (
        lambda node: class_contains(node, "result"),
        lambda node: class_contains(node, "judge"),
        lambda node: class_contains(node, "ant-message"),
        lambda node: class_contains(node, "submission"),
        lambda node: class_contains(node, "status"),
    )

    def parse_problem_set_candidates(self, snapshot: ProblemSetPageSnapshot) -> list[ProblemSetCandidate]:
        root = parse_html_document(snapshot.html)
        candidates: dict[str, ProblemSetCandidate] = {}
        order = 0

        for node in iter_link_nodes(root):
            candidate = self._extract_problem_set_candidate_from_node(node, snapshot.target_url, order)
            order += 1
            if not candidate:
                continue
            existing = candidates.get(candidate.id)
            if existing and (existing.score > candidate.score or existing.order <= candidate.order):
                continue
            candidates[candidate.id] = candidate

        if not candidates:
            for link in snapshot.links:
                candidate = self._extract_problem_set_candidate_from_link(link, snapshot.target_url, order)
                order += 1
                if candidate and candidate.id not in candidates:
                    candidates[candidate.id] = candidate

        return sorted(candidates.values(), key=lambda item: (-item.score, item.order, item.name))

    def parse_problem_type_options(self, snapshot: CapturedPageSnapshot) -> list[ProblemTypeOption]:
        root = parse_html_document(snapshot.html)
        options: list[ProblemTypeOption] = []
        seen_urls: set[str] = set()

        for node in iter_link_nodes(root):
            href = self._normalize_site_url(node.attr("href") or node.attr("data-href"))
            if "/exam/problems/type/" not in href:
                continue
            text = node.text_content().split("\n")[0].strip()
            if text and href not in seen_urls:
                options.append(ProblemTypeOption(name=text, url=href))
                seen_urls.add(href)

        if options:
            return options

        for link in snapshot.links:
            href = self._normalize_site_url(link.href)
            text = link.text.split("\n")[0].strip()
            if text and "/exam/problems/type/" in href and href not in seen_urls:
                options.append(ProblemTypeOption(name=text, url=href))
                seen_urls.add(href)
        return options

    def parse_problem_rows(self, snapshot: ProblemTableSnapshot) -> list[ProblemRow]:
        root = parse_html_document(snapshot.html)
        rows = self._extract_table_rows(root)
        problems: list[ProblemRow] = []
        problem_urls = self._extract_problem_urls(snapshot)

        for row_index, row in enumerate(rows):
            cells = [node for node in row.iter_descendants() if node.tag == "td"]
            if len(cells) < 3:
                continue

            label_index = 1 if len(cells) > 1 else 0
            title_index = 2 if len(cells) > 2 else 1
            label = cells[label_index].text_content()
            title_link = first_descendant(cells[title_index], lambda node: node.tag == "a")
            title = title_link.text_content() if title_link else cells[title_index].text_content()
            url = ""
            if title_link:
                url = self._normalize_site_url(title_link.attr("href"))
            if not url and row_index < len(problem_urls):
                url = problem_urls[row_index]
            row_text = row.text_content()
            status_text = " | ".join(cell.text_content() for cell in cells if cell.text_content())
            if label and title and ("-" in label or len(title) > 1):
                problems.append(
                    ProblemRow(
                        label=label,
                        title=title,
                        row_index=row_index,
                        url=url,
                        status_text=(status_text or row_text)[:240],
                        accepted=self.text_looks_accepted(row_text),
                    )
                )

        return problems or self._parse_problem_rows_from_text(snapshot.body_text)

    def parse_problem_content(self, snapshot: ProblemStatementSnapshot) -> ProblemContent:
        root = parse_html_document(snapshot.html)
        title = self._extract_problem_title(root) or self._derive_problem_title_from_page(snapshot.title)
        content = self._extract_problem_statement_text(root)
        if not content:
            content = normalize_text(snapshot.body_text)
        return ProblemContent(
            title=title.strip(),
            content=content.strip(),
            url=snapshot.final_url,
            raw_text=normalize_text(snapshot.body_text),
        )

    def extract_submission_result_regions(self, snapshot: SubmissionResultSnapshot) -> list[str]:
        root = parse_html_document(snapshot.html)
        regions: list[str] = []
        for node in root.iter_descendants():
            if not any(matcher(node) for matcher in self.RESULT_MATCHERS):
                continue
            text = node.text_content()
            if text and self._looks_like_submission_result_block(text) and text not in regions:
                regions.append(text)
        if regions:
            return regions[:8]
        return []

    def _extract_problem_set_candidate_from_node(
        self,
        node: HtmlNode,
        source_url: str,
        order: int,
    ) -> ProblemSetCandidate | None:
        href = self._normalize_site_url(node.attr("href") or node.attr("data-href"))
        if "/problem-sets/" not in href:
            return None

        problem_set_id = href.split("/problem-sets/")[1].split("/")[0].split("?")[0]
        if problem_set_id in {"", "dashboard", "active", "all"}:
            return None

        name = (node.text_content() or node.attr("title") or node.attr("aria-label")).replace("\n", " ").strip()
        if not name:
            return None

        origin = "menu" if self._find_problem_set_context(node) is not None else "page"
        context_text = self._read_candidate_context(node)
        score = self._score_problem_set_candidate(name, href, source_url, origin, context_text)
        metadata = self._derive_problem_set_metadata(name, context_text, source_url)
        course_name = str(metadata["course_name"] or "")
        teacher_name = str(metadata["teacher_name"] or "")
        deadline = str(metadata["deadline"] or "")
        problem_count = metadata["problem_count"] if isinstance(metadata["problem_count"], int) else None
        status = str(metadata["status"] or "")
        return ProblemSetCandidate(
            id=problem_set_id,
            name=name,
            url=href,
            source=source_url,
            origin=origin,
            score=score,
            order=order,
            context=context_text[:160],
            course_name=course_name,
            teacher_name=teacher_name,
            deadline=deadline,
            problem_count=problem_count,
            status=status,
        )

    def _extract_problem_set_candidate_from_link(
        self,
        link: PageLink,
        source_url: str,
        order: int,
    ) -> ProblemSetCandidate | None:
        href = self._normalize_site_url(link.href)
        if "/problem-sets/" not in href:
            return None
        problem_set_id = href.split("/problem-sets/")[1].split("/")[0].split("?")[0]
        if problem_set_id in {"", "dashboard", "active", "all"}:
            return None
        name = link.text.replace("\n", " ").strip()
        if not name:
            return None
        return ProblemSetCandidate(
            id=problem_set_id,
            name=name,
            url=href,
            source=source_url,
            origin="page",
            score=self._score_problem_set_candidate(name, href, source_url, "page", ""),
            order=order,
            course_name=name[:80],
            status="active" if "/problem-sets/active" in source_url else "history",
        )

    def _find_problem_set_context(self, node: HtmlNode) -> HtmlNode | None:
        current = node.parent
        while current is not None:
            if current.tag in self.PROBLEM_SET_CONTEXT_TAGS:
                return current
            if any(class_contains(current, fragment) for fragment in self.PROBLEM_SET_CONTEXT_CLASS_FRAGMENTS):
                return current
            current = current.parent
        return None

    def _read_candidate_context(self, node: HtmlNode) -> str:
        context = self._find_problem_set_context(node)
        return context.text_content() if context else ""

    def _extract_table_rows(self, root: HtmlNode) -> list[HtmlNode]:
        tables = all_descendants(root, lambda node: node.tag == "table" and class_contains(node, "DataTable_PaQds"))
        if not tables:
            tables = all_descendants(root, lambda node: node.tag == "table")
        rows: list[HtmlNode] = []
        for table in tables:
            tbody = first_descendant(table, lambda node: node.tag == "tbody")
            search_root = tbody or table
            table_rows = [node for node in search_root.iter_descendants() if node.tag == "tr"]
            if table_rows:
                rows.extend(table_rows)
                break
        return rows

    def _parse_problem_rows_from_text(self, body_text: str) -> list[ProblemRow]:
        problems: list[ProblemRow] = []
        lines = [line.strip() for line in normalize_text(body_text).splitlines() if line.strip()]
        pattern = re.compile(
            r"^(?P<label>[A-Za-z0-9]+(?:-[A-Za-z0-9]+)+)\s+(?P<title>.+?)(?:\s{2,}|\s+-\s+)(?P<status>.+)$"
        )
        for row_index, line in enumerate(lines):
            match = pattern.match(line)
            if not match:
                continue
            problems.append(
                ProblemRow(
                    label=match.group("label").strip(),
                    title=match.group("title").strip(),
                    row_index=row_index,
                    status_text=match.group("status").strip()[:240],
                    accepted=self.text_looks_accepted(match.group("status")),
                )
            )
        return problems

    def _extract_problem_title(self, root: HtmlNode) -> str:
        for matcher in self.TITLE_MATCHERS:
            for node in root.iter_descendants():
                if not matcher(node):
                    continue
                text = node.text_content()
                if 3 < len(text) < 200 and any(ch.isdigit() for ch in text):
                    return text
        return ""

    def _extract_problem_statement_text(self, root: HtmlNode) -> str:
        for matcher in self.PROBLEM_STATEMENT_MATCHERS:
            for node in root.iter_descendants():
                if not matcher(node):
                    continue
                text = node.text_content()
                if len(text) > 20:
                    return text
        return ""

    def _extract_problem_urls(self, snapshot: ProblemTableSnapshot) -> list[str]:
        urls: list[str] = []
        seen: set[str] = set()
        for link in snapshot.links:
            href = self._normalize_site_url(link.href)
            if "problemSetProblemId=" not in href:
                continue
            if href in seen:
                continue
            seen.add(href)
            urls.append(href)
        return urls

    @staticmethod
    def _derive_problem_title_from_page(page_title: str) -> str:
        title = normalize_text(page_title)
        if " - " in title:
            return title.split(" - ", 1)[0].strip()
        return title

    @staticmethod
    def _looks_like_submission_result_block(text: str) -> bool:
        normalized = normalize_text(text)
        if not normalized:
            return False
        if normalized in {"输出格式:", "输入格式:"}:
            return False
        return SubmissionResultNormalizer.looks_like_result_line(normalized)

    def _score_problem_set_candidate(
        self,
        name: str,
        href: str,
        source_url: str,
        origin: str,
        context_text: str,
    ) -> int:
        score = 0
        source_path = urlparse(source_url).path
        haystack = " ".join([name, href, context_text]).lower()

        if source_path.startswith("/problem-sets/active"):
            score += 80
        elif source_path.startswith("/course-class"):
            score += 35
        elif source_path.startswith("/problem-sets/dashboard"):
            score += 20
        elif source_path.startswith("/dashboard"):
            score += 15
        elif source_path.startswith("/home/"):
            score += 10

        if origin == "menu":
            score += 30

        positive_keywords = [
            "作业",
            "课程",
            "班级",
            "课堂",
            "教学班",
            "考试",
            "练习",
            "实验",
            "assignment",
            "course",
            "class",
            "exam",
        ]
        negative_keywords = ["题集广场", "推荐", "公开", "全部题集", "all problem sets", "recommend"]
        if any(keyword in haystack for keyword in positive_keywords):
            score += 20
        if any(keyword in haystack for keyword in negative_keywords):
            score -= 20
        return score

    def _derive_problem_set_metadata(
        self,
        name: str,
        context_text: str,
        source_url: str,
    ) -> dict[str, str | int | None]:
        local_context = self._problem_set_local_context(name, context_text)
        compact = _clean_problem_set_metadata_text(" ".join(((local_context or context_text) or "").split()))
        compact = self._strip_problem_set_context_prefix(compact, name)
        compact = _clean_problem_set_metadata_text(compact)
        name_compact = _clean_problem_set_metadata_text(" ".join((name or "").split()))
        deadline_match = re.search(r"(\d{4}[-/]\d{1,2}[-/]\d{1,2}(?:\s+\d{1,2}:\d{2})?)", name_compact)
        if deadline_match is None and local_context:
            deadline_match = re.search(r"(\d{4}[-/]\d{1,2}[-/]\d{1,2}(?:\s+\d{1,2}:\d{2})?)", compact)
        problem_count_match = re.search(r"(\d+)\s*(?:题|道题|problems?)", compact, re.IGNORECASE)
        status: str = "active" if "/problem-sets/active" in source_url else "history"
        if any(keyword in compact.lower() for keyword in ["截止", "due", "deadline"]):
            status = "due"
        course_name: str = ""
        teacher_name: str = ""
        problem_count: int | None = int(problem_count_match.group(1)) if problem_count_match else None
        parts = [part.strip() for part in re.split(r"[|/>-]+", compact) if part.strip()]
        if parts:
            course_name = _clean_problem_set_metadata_text(parts[0][:80])
        if len(parts) > 1:
            teacher_name = _clean_problem_set_metadata_text(parts[1][:80])
        if not course_name:
            course_name = _clean_problem_set_metadata_text(name[:80])
        return {
            "course_name": course_name,
            "teacher_name": teacher_name,
            "deadline": deadline_match.group(1) if deadline_match else "",
            "problem_count": problem_count,
            "status": status,
        }

    @classmethod
    def _problem_set_local_context(cls, name: str, context_text: str) -> str:
        lines = [line.strip() for line in normalize_text(context_text).splitlines() if line.strip()]
        title = cls._problem_set_title_anchor(name)
        title_key = cls._problem_set_context_key(title)
        if not lines or not title_key:
            return ""
        for index, line in enumerate(lines):
            line_key = cls._problem_set_context_key(line)
            if line_key and (line_key == title_key or title_key in line_key or line_key in title_key):
                return "\n".join(lines[index : index + 6])
        return ""

    @staticmethod
    def _problem_set_title_anchor(name: str) -> str:
        compact = " ".join((name or "").split()).strip()
        if not compact:
            return ""
        parts = re.split(
            r"\s*(?:关闭时间|开放时间|截止时间|提交时间|结束时间|截止|截至|due|deadline|close(?:d)?\s*time)\s*[:：]?",
            compact,
            maxsplit=1,
            flags=re.IGNORECASE,
        )
        return parts[0].strip()

    @staticmethod
    def _problem_set_context_key(value: str) -> str:
        return re.sub(r"\s+", "", value or "").casefold()

    @staticmethod
    def _strip_problem_set_context_prefix(text: str, title: str) -> str:
        compact = " ".join((text or "").split()).strip()
        clean_title = " ".join((title or "").split()).strip()
        if not compact or not clean_title:
            return compact
        for prefix in ("进行中", "已结束", "未开始", "已完成", "active", "history"):
            if compact.casefold().startswith(prefix.casefold()):
                remainder = compact[len(prefix) :].lstrip(" \t|/>-·•／｜—–")
                if remainder:
                    compact = remainder
                break
        if compact.casefold().startswith(clean_title.casefold()):
            remainder = compact[len(clean_title) :].lstrip(" \t|/>-·•／｜—–")
            if remainder:
                return remainder
        return compact

    @staticmethod
    def _normalize_site_url(href: str) -> str:
        if not href:
            return ""
        return urljoin(config.PTA_BASE_URL + "/", href)

    @staticmethod
    def text_looks_accepted(text: str) -> bool:
        lower = (text or "").lower()
        rejected = ("未通过", "部分正确", "not accepted", "partially accepted", "partially correct")
        if any(keyword in lower for keyword in rejected):
            return False
        return any(keyword in lower for keyword in ["accepted", "通过", "答案正确", "满分"])


class SubmissionResultNormalizer:
    RULES = (
        ("wrong_answer", ("wrong answer", "答案错误", "未通过", "部分正确", "not accepted", "partially accepted", "partially correct")),
        ("accepted", ("accepted", "通过", "答案正确", "满分")),
        ("compile_error", ("compile error", "compilation error", "编译错误", "编译失败")),
        ("runtime_error", ("runtime error", "segmentation fault", "segmentation", "运行错误", "段错误")),
        ("time_limit", ("time limit exceeded", "time limit", "tle", "超时")),
        ("format_error", ("presentation error", "format error", "格式错误", "输出格式")),
    )

    def normalize(self, source: str | SubmissionResultSnapshot) -> SubmissionVerdict:
        if isinstance(source, SubmissionResultSnapshot):
            raw_text = "\n".join(source.result_regions).strip() or normalize_text(source.body_text)
        else:
            raw_text = normalize_text(source)
        lowered = raw_text.lower()

        for kind, patterns in self.RULES:
            matched = [pattern for pattern in patterns if pattern in lowered]
            if matched:
                return SubmissionVerdict(
                    kind=kind,
                    raw_text=raw_text,
                    summary=raw_text or self._default_summary(kind),
                    matched_rules=matched,
                    accepted=kind == "accepted",
                )

        return SubmissionVerdict(
            kind="unknown",
            raw_text=raw_text,
            summary=raw_text or self._default_summary("unknown"),
            accepted=False,
        )

    @classmethod
    def looks_like_result_line(cls, line: str) -> bool:
        lowered = (line or "").lower()
        return any(pattern in lowered for _, patterns in cls.RULES for pattern in patterns)

    @staticmethod
    def _default_summary(kind: str) -> str:
        if kind == "accepted":
            return "Submission accepted."
        if kind == "unknown":
            return "Submission sent, but no judge feedback was captured."
        return f"Submission ended with {kind}."


class ProblemStatementStructurer:
    SECTION_HEADERS = {
        "input": ("input", "输入", "输入格式", "input specification"),
        "output": ("output", "输出", "输出格式", "output specification"),
        "constraints": ("constraints", "constraint", "约束", "限制", "范围"),
        "examples": (
            "sample input",
            "sample output",
            "example input",
            "example output",
            "输入样例",
            "输出样例",
            "样例输入",
            "样例输出",
        ),
        "notes": ("note", "notes", "hint", "提示", "备注", "说明", "注意"),
    }

    CHROME_PATTERNS = (
        r"^\s*(collect|favorite|back|submit)\s*$",
        r"^\s*(收藏|返回|提交)\s*$",
        r"^\s*(code length limit|time limit|memory limit).*$",
        r"^\s*(代码长度限制|时间限制|内存限制).*$",
        r"^\s*(author|source|unit test).*$",
        r"^\s*(题目总览|作答 / 题数|图例|toggle sidebar|上一题|下一题|全屏浏览|切换布局).*$",
        r"^\s*(测试用例|无提交记录|提交本题作答|概览|题目列表|提交列表|排名|答题中).*$",
        r"^\s*(复制内容|格式|全屏|c \(gcc\)|1)$",
        r"^\s*(分数\s+\d+|单位\s+.+|作者\s+.+|代码长度限制|时间限制|内存限制|栈限制).*$",
    )

    def clean_lines(self, text: str) -> list[str]:
        normalized = normalize_text(text)
        lines = [line.strip() for line in normalized.splitlines() if line.strip()]
        return [line for line in lines if not self._looks_like_noise(line)]

    def split_sections(self, text: str) -> dict[str, list[str]]:
        lines = self.clean_lines(text)
        sections: dict[str, list[str]] = {
            "statement": [],
            "input": [],
            "output": [],
            "constraints": [],
            "examples": [],
            "notes": [],
        }
        active_section = "statement"
        current_example: list[str] = []

        for line in lines:
            section = self._detect_section(line)
            if section:
                if active_section == "examples" and current_example:
                    sections["examples"].append("\n".join(current_example))
                    current_example = []
                active_section = section
                if section == "examples":
                    current_example.append(line)
                continue

            if active_section == "examples":
                current_example.append(line)
                continue
            sections[active_section].append(line)

        if current_example:
            sections["examples"].append("\n".join(current_example))

        if not sections["statement"]:
            sections["statement"] = lines
        return sections

    def _detect_section(self, line: str) -> str | None:
        lowered = line.lower()
        for section, headers in self.SECTION_HEADERS.items():
            if any(lowered.startswith(header.lower()) for header in headers):
                return section
        return None

    def _looks_like_noise(self, line: str) -> bool:
        return any(re.match(pattern, line, flags=re.IGNORECASE) for pattern in self.CHROME_PATTERNS)


def problem_text_looks_structured(text: str) -> bool:
    lowered = normalize_text(text).lower()
    return any(token in lowered for token in PROBLEM_TEXT_TOKENS)
