import urllib.request
import urllib.parse
import xml.etree.ElementTree as ET
import re
import os

# Search and filtering configuration.
MUST_INCLUDE = "speculative decoding"
ANY_INCLUDE = ["multimodal", "vision-language", "vlm", "video"]
MULTIMODAL_PATTERNS = [
    r"\bmultimodal\b",
    r"\bvision[-\s]+language\b",
    r"\bl?vlms?\b",
]
VIDEO_PATTERNS = [
    r"\bvideo[-\s]+llms?\b",
    r"\bvideo[-\s]+large[-\s]+language[-\s]+models?\b",
    r"\bvid[-\s]*llms?\b",
]
DOMAIN_PATTERNS = MULTIMODAL_PATTERNS + VIDEO_PATTERNS
EXCLUDE_PATTERNS = [
    r"\bvla\b",
    r"\bvision[-\s]+language[-\s]+action\b",
]

# Speculative video generation: a speculative propose/accept mechanism
# applied to generating video (not Video LLM understanding). Filtering is
# deliberately strict -- quality over quantity.
VIDEO_GEN_MECHANISM_TERMS = [
    "speculative decoding",
    "speculative sampling",
    "speculative drafting",
    "speculative streaming",
    "speculative diffusion",
    "speculative forcing",
    "speculative flow matching",
    "draft-verify",
    "learned verifier",
]
VIDEO_GEN_DOMAIN_TERMS = [
    "video generation",
    "autoregressive video",
    "diffusion video",
    "video diffusion",
    "interactive video",
]
VIDEO_GEN_MECHANISM_PATTERNS = [
    r"\bspeculative\s+(decoding|sampling|drafting|streaming|diffusion|"
    r"verification|forcing|flow\s+matching)\b",
    r"\bdraft[-\s]+(and[-\s]+)?verif\w*\b",
    r"\bverif\w*[-\s]+(guided|based)\b.{0,60}\bdraft\w*\b",
    r"\blearned\s+verifier\b",
    r"\bspeculative\s+verifier\b",
    r"\bpropos\w+\b.{0,80}\b(accept\w*|reject\w*)\b",
]
VIDEO_GEN_DOMAIN_PATTERNS = [
    r"\bvideo\s+generation\b",
    r"\bautoregressive\s+video\b",
    r"\bvideo\s+diffusion\b",
    r"\bdiffusion\s+video\b",
    r"\binteractive\s+video\b",
    r"\b(text|image)[-\s]+to[-\s]+video\b",
    r"\bvideo\s+synthesis\b",
    r"\bgenerating\s+videos?\b",
    r"\bstreaming\s+video\s+generation\b",
    r"\bworld\s+models?\b.{0,60}\bvideo\b",
]
VIDEO_GEN_EXCLUDE_PATTERNS = EXCLUDE_PATTERNS + [
    r"\brobots?\b",
    r"\brobotic\b",
    r"\bmanipulation\b",
    r"\bvideo[-\s]+llms?\b",
    r"\bvideo[-\s]+large[-\s]+language[-\s]+models?\b",
    r"\bvideo\s+understanding\b",
    r"\bvideo\s+question\s+answering\b",
]

START_MARKER = "<!-- PAPERS_START -->"
END_MARKER = "<!-- PAPERS_END -->"
VIDEO_START_MARKER = "<!-- VIDEO_PAPERS_START -->"
VIDEO_END_MARKER = "<!-- VIDEO_PAPERS_END -->"
VIDEO_GEN_START_MARKER = "<!-- VIDEO_GEN_PAPERS_START -->"
VIDEO_GEN_END_MARKER = "<!-- VIDEO_GEN_PAPERS_END -->"
README_FILE = "README.md"

def check_logic_strictly(title, summary=""):
    """Return True when a paper matches the repository topic."""
    full_text = title.lower()

    if any(re.search(pattern, full_text) for pattern in EXCLUDE_PATTERNS):
        return False

    if MUST_INCLUDE not in full_text:
        return False

    return any(re.search(pattern, full_text) for pattern in DOMAIN_PATTERNS)


def is_video_paper(title):
    """Return True when the title identifies a video-focused paper."""
    title_text = title.lower()
    return any(re.search(pattern, title_text) for pattern in VIDEO_PATTERNS)


def check_video_generation_logic(title, summary=""):
    """Return True for speculative mechanisms applied to video generation.

    Title and summary together must show both a speculative propose/accept
    mechanism and a video-generation domain, and the title itself must
    mention at least one of the two. Generic diffusion acceleration
    (caching, distillation, quantization) without a speculative mechanism,
    Video LLM understanding, and robot/VLA action work are excluded.
    """
    title_text = title.lower()
    full_text = f"{title_text} {summary.lower()}"

    if any(re.search(pattern, full_text)
           for pattern in VIDEO_GEN_EXCLUDE_PATTERNS):
        return False

    has_mechanism = any(re.search(pattern, full_text)
                        for pattern in VIDEO_GEN_MECHANISM_PATTERNS)
    has_domain = any(re.search(pattern, full_text)
                     for pattern in VIDEO_GEN_DOMAIN_PATTERNS)
    if not (has_mechanism and has_domain):
        return False

    title_mentions_topic = (
        any(re.search(pattern, title_text)
            for pattern in VIDEO_GEN_MECHANISM_PATTERNS)
        or any(re.search(pattern, title_text)
               for pattern in VIDEO_GEN_DOMAIN_PATTERNS)
    )
    return title_mentions_topic


def build_search_query():
    """Build the broad arXiv query; local regexes perform strict filtering."""
    domain_query = " OR ".join(f'all:"{term}"' for term in ANY_INCLUDE)
    return f'all:"{MUST_INCLUDE}" AND ({domain_query})'


def build_video_generation_query():
    """Build the arXiv query for speculative video generation papers."""
    mechanism_query = " OR ".join(
        f'all:"{term}"' for term in VIDEO_GEN_MECHANISM_TERMS
    )
    domain_query = " OR ".join(
        f'all:"{term}"' for term in VIDEO_GEN_DOMAIN_TERMS
    )
    return f'({mechanism_query}) AND ({domain_query})'


def fetch_arxiv_papers():
    """Fetch the latest arXiv papers that match the configured topic."""
    return _fetch_papers(build_search_query(), check_logic_strictly)


def fetch_video_generation_papers():
    """Fetch the latest speculative video generation papers from arXiv."""
    return _fetch_papers(
        build_video_generation_query(), check_video_generation_logic
    )


def _fetch_papers(search_query, filter_fn):
    """Fetch recent arXiv papers for a query, keeping strict-filter matches."""
    base_url = 'http://export.arxiv.org/api/query?'

    params = {
        'search_query': search_query,
        'start': 0,
        'max_results': 200,
        'sortBy': 'submittedDate',
        'sortOrder': 'descending'
    }

    url = base_url + urllib.parse.urlencode(params)

    try:
        response = urllib.request.urlopen(url, timeout=30)
        root = ET.fromstring(response.read())
        namespace = {'atom': 'http://www.w3.org/2005/Atom'}

        papers = []
        for entry in root.findall('atom:entry', namespace):
            raw_title = entry.find('atom:title', namespace).text.replace('\n', ' ').strip()
            summary = entry.find('atom:summary', namespace).text.replace('\n', ' ').strip()
            paper_id = entry.find('atom:id', namespace).text
            published = entry.find('atom:published', namespace).text[:10]
            link = paper_id

            if not filter_fn(raw_title, summary):
                continue

            papers.append({
                'date': published,
                'title': raw_title.replace('|', '-'),
                'link': link,
                'id': paper_id
            })
        return papers
    except Exception as e:
        print(f"Error fetching arXiv: {e}")
        return []


def arxiv_base_id(arxiv_id):
    """Return an arXiv ID without the version suffix."""
    return arxiv_id.split('/')[-1].split('v')[0]


def build_papers_block(existing_content, new_rows):
    """Insert new paper rows after the Markdown table separator."""
    lines = existing_content.strip('\n').splitlines()
    has_header = any("| Date | Title |" in line for line in lines)
    separator_index = next((i for i, line in enumerate(lines) if "|:---" in line), None)

    if not has_header or separator_index is None:
        lines = ["| Date | Title |", "|:---:|:---|"]
        separator_index = 1

    updated_lines = lines[:separator_index + 1] + new_rows + lines[separator_index + 1:]
    return "\n" + "\n".join(updated_lines) + "\n"


def update_readme():
    """Update README.md with newly discovered papers."""
    if not os.path.exists(README_FILE):
        print("README.md not found!")
        return

    with open(README_FILE, 'r', encoding='utf-8') as f:
        content = f.read()

    marker_pairs = {
        'multimodal': (START_MARKER, END_MARKER),
        'video': (VIDEO_START_MARKER, VIDEO_END_MARKER),
        'video_gen': (VIDEO_GEN_START_MARKER, VIDEO_GEN_END_MARKER),
    }
    table_matches = {}
    for category, (start_marker, end_marker) in marker_pairs.items():
        pattern = re.compile(
            f'{re.escape(start_marker)}(.*?){re.escape(end_marker)}',
            re.DOTALL,
        )
        match = pattern.search(content)
        if not match:
            print(f"README markers not found: {start_marker} and {end_marker}")
            return
        table_matches[category] = match

    existing_ids = set()
    for match in table_matches.values():
        links = re.findall(
            r'\(https?://arxiv.org/abs/([\d.]+)[v\d]*\)',
            match.group(1),
        )
        existing_ids.update(links)

    new_papers = fetch_arxiv_papers()
    unique_new_papers = [p for p in new_papers if arxiv_base_id(p['id']) not in existing_ids]

    new_video_gen_papers = fetch_video_generation_papers()
    unique_video_gen_papers = [
        p for p in new_video_gen_papers
        if arxiv_base_id(p['id']) not in existing_ids
    ]

    if not unique_new_papers and not unique_video_gen_papers:
        print("No new papers found.")
        return

    papers_by_category = {'multimodal': [], 'video': [], 'video_gen': []}
    for p in unique_new_papers:
        category = 'video' if is_video_paper(p['title']) else 'multimodal'
        papers_by_category[category].append(p)
    papers_by_category['video_gen'] = unique_video_gen_papers

    print(
        f"Found {len(papers_by_category['multimodal'])} new multimodal papers, "
        f"{len(papers_by_category['video'])} new video papers, and "
        f"{len(papers_by_category['video_gen'])} new video generation papers!"
    )

    updated_content = content
    for category, papers in papers_by_category.items():
        if not papers:
            continue

        start_marker, end_marker = marker_pairs[category]
        pattern = re.compile(
            f'{re.escape(start_marker)}(.*?){re.escape(end_marker)}',
            re.DOTALL,
        )
        match = pattern.search(updated_content)
        new_rows = [
            f"| {p['date']} | [{p['title']}]({p['link']}) |"
            for p in papers
        ]
        updated_block = build_papers_block(match.group(1), new_rows)
        updated_content = (
            updated_content[:match.start(1)]
            + updated_block
            + updated_content[match.end(1):]
        )

    with open(README_FILE, 'w', encoding='utf-8') as f:
        f.write(updated_content)

if __name__ == "__main__":
    update_readme()
