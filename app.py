import ipaddress
import json
import os
import re
import socket
from collections import deque
from typing import Any
from urllib.parse import urljoin, urlparse

import requests
import streamlit as st
from groq import Groq

try:
    from bs4 import BeautifulSoup
except ModuleNotFoundError:
    st.set_page_config(page_title="ShopSense AI — Setup Required", page_icon="⚠️")
    st.error(
        "Missing dependency `beautifulsoup4`. Add `requirements.txt` with "
        "`beautifulsoup4>=4.12.0` to your repository root and reboot the app."
    )
    st.stop()

# ---------------------------------------------------------------------------
# Page Config & Responsive Styling (Dark/Light Safe)
# ---------------------------------------------------------------------------
st.set_page_config(
    page_title="ShopSense AI — Store Analyzer & Shopping Agent",
    page_icon="🛍️",
    layout="wide",
    initial_sidebar_state="expanded",
)

CUSTOM_CSS = """
<style>
    .block-container {
        padding-top: 1.5rem;
        padding-bottom: 2.5rem;
        max-width: 1240px;
    }
    .hero-card {
        background: linear-gradient(135deg, #0f172a 0%, #1e293b 55%, #0f766e 100%);
        color: #f8fafc;
        padding: 1.5rem 1.75rem;
        border-radius: 16px;
        border: 1px solid rgba(255, 255, 255, 0.14);
        margin-bottom: 1.25rem;
    }
    .hero-card h1 {
        margin: 0 0 0.35rem 0;
        font-size: 1.85rem;
        font-weight: 700;
        letter-spacing: -0.02em;
    }
    .hero-card p {
        margin: 0;
        color: #cbd5e1;
        font-size: 0.98rem;
    }
    .metric-box {
        background: #111827;
        border: 1px solid #334155;
        border-radius: 12px;
        padding: 0.85rem 1rem;
        min-height: 82px;
    }
    .metric-label {
        font-size: 0.75rem;
        text-transform: uppercase;
        letter-spacing: 0.05em;
        color: #94a3b8;
        font-weight: 600;
    }
    .metric-value {
        font-size: 1.15rem;
        font-weight: 700;
        color: #f8fafc;
        margin-top: 0.25rem;
        overflow-wrap: anywhere;
    }
    .badge-ok {
        display: inline-block;
        background: #dcfce7;
        color: #166534;
        padding: 0.25rem 0.65rem;
        border-radius: 999px;
        font-size: 0.82rem;
        font-weight: 600;
    }
    .badge-bad {
        display: inline-block;
        background: #fee2e2;
        color: #991b1b;
        padding: 0.25rem 0.65rem;
        border-radius: 999px;
        font-size: 0.82rem;
        font-weight: 600;
    }
    @media (max-width: 768px) {
        .hero-card h1 { font-size: 1.4rem; }
    }
</style>
"""
st.markdown(CUSTOM_CSS, unsafe_allow_html=True)

DEFAULT_MODELS = [
    "openai/gpt-oss-120b",
    "openai/gpt-oss-20b",
    "meta-llama/llama-4-scout-17b-16e-instruct",
]

DEFAULT_MAX_PAGES = 6
DEFAULT_TEMPERATURE = 0.2

STRONG_ECOM_PHRASES = (
    "add to cart",
    "add to bag",
    "buy now",
    "proceed to checkout",
    "shopping cart",
    "shopping bag",
    "in stock",
    "out of stock",
    "sold out",
    "cash on delivery",
    "add to wishlist",
)

SUPPORT_ECOM_PHRASES = (
    "return policy",
    "refund policy",
    "warranty",
    "guarantee",
    "shipping policy",
    "subtotal",
    "sku",
)

NON_ECOM_DOMAINS = (
    "cricbuzz.com",
    "espncricinfo.com",
    "espn.com",
    "wikipedia.org",
    "bbc.com",
    "cnn.com",
    "reddit.com",
    "youtube.com",
    "news.",
)

PRICE_PATTERN = re.compile(
    r"(?:PKR|Rs\.?|USD|\$|EUR|€|GBP|£|AED|SAR|INR|₹)\s?\d[\d,]*(?:\.\d{1,2})?",
    re.IGNORECASE,
)
DOMAIN_PATTERN = re.compile(
    r"^(?:[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?\.)+[a-zA-Z]{2,}$"
)

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}


# ---------------------------------------------------------------------------
# URL & Security Helpers
# ---------------------------------------------------------------------------
def normalize_and_validate_url(raw_url: str) -> tuple[bool, str, str]:
    cleaned = (raw_url or "").strip()
    if not cleaned:
        return False, "", "Please enter a website URL."

    if not re.match(r"^https?://", cleaned, flags=re.IGNORECASE):
        cleaned = f"https://{cleaned}"

    parsed = urlparse(cleaned)
    if parsed.scheme not in ("http", "https"):
        return False, "", "URL must start with http:// or https://."

    host = (parsed.hostname or "").strip().lower()
    if not host or host in ("localhost", "127.0.0.1", "0.0.0.0"):
        return False, "", "Local or IP-only addresses are not supported."

    if not DOMAIN_PATTERN.match(host):
        return False, "", "URL does not match a standard domain pattern (e.g., store.com)."

    try:
        addr_info = socket.getaddrinfo(host, None)
        for info in addr_info:
            ip = ipaddress.ip_address(info[4][0])
            if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
                return False, "", "Private or internal network addresses are blocked."
    except socket.gaierror:
        return False, "", f"Could not resolve domain '{host}'. Check spelling or connection."

    normalized = parsed._replace(fragment="").geturl()
    return True, normalized, "Valid URL format."


def fetch_html(url: str, timeout: int = 12) -> tuple[str, str]:
    resp = requests.get(url, headers=HEADERS, timeout=timeout, allow_redirects=True)
    resp.raise_for_status()
    content_type = resp.headers.get("Content-Type", "").lower()
    if "html" not in content_type and "xml" not in content_type:
        raise ValueError(f"Unsupported content type: {content_type or 'unknown'}")
    return resp.text, resp.url


def extract_json_ld_products(soup: BeautifulSoup, page_url: str) -> list[dict[str, Any]]:
    products: list[dict[str, Any]] = []
    for script in soup.find_all("script", type="application/ld+json"):
        raw = script.string or script.get_text() or ""
        if not raw.strip():
            continue
        try:
            data = json.loads(raw)
        except Exception:
            continue

        items = data if isinstance(data, list) else [data]
        stack = list(items)
        while stack:
            node = stack.pop()
            if isinstance(node, dict):
                if "@graph" in node and isinstance(node["@graph"], list):
                    stack.extend(node["@graph"])
                node_type = node.get("@type")
                types = node_type if isinstance(node_type, list) else [node_type]
                if any(t and "product" in str(t).lower() for t in types):
                    offers = node.get("offers", {})
                    if isinstance(offers, list):
                        offers = offers[0] if offers else {}
                    if not isinstance(offers, dict):
                        offers = {}
                    products.append(
                        {
                            "name": str(node.get("name", "Unnamed Product")).strip(),
                            "price": str(offers.get("price") or node.get("price") or "N/A"),
                            "currency": str(offers.get("priceCurrency") or ""),
                            "availability": str(offers.get("availability") or "Unknown"),
                            "url": str(offers.get("url") or node.get("url") or page_url),
                        }
                    )
    return products


def crawl_store(start_url: str, max_pages: int = DEFAULT_MAX_PAGES) -> dict[str, Any]:
    base_domain = (urlparse(start_url).hostname or "").lower()

    visited: set[str] = set()
    queue: deque[str] = deque([start_url])
    pages: list[dict[str, Any]] = []
    all_products: list[dict[str, Any]] = []
    prices_found: list[str] = []
    strong_hits: set[str] = set()
    support_hits: set[str] = set()
    commerce_links: set[str] = set()

    priority_tokens = ("product", "item", "shop", "collection", "cart", "checkout", "warranty", "return", "faq")
    commerce_link_tokens = ("/cart", "/checkout", "/product", "/products", "/collections", "/shop", "/store")

    while queue and len(visited) < max_pages:
        current = queue.popleft()
        if current in visited:
            continue
        visited.add(current)

        try:
            html, final_url = fetch_html(current)
        except Exception as exc:
            if not pages:
                raise RuntimeError(f"Failed to fetch {current}: {exc}") from exc
            continue

        soup = BeautifulSoup(html, "html.parser")
        title = soup.title.string.strip() if soup.title and soup.title.string else final_url

        all_products.extend(extract_json_ld_products(soup, final_url))

        for a in soup.find_all("a", href=True):
            href = urljoin(final_url, a["href"].split("#")[0].strip())
            p = urlparse(href)
            if p.scheme not in ("http", "https") or (p.hostname or "").lower() != base_domain:
                continue
            low_path = p.path.lower()
            if any(tok in low_path for tok in commerce_link_tokens):
                commerce_links.add(low_path)
            if href not in visited and href not in queue:
                if any(tok in href.lower() for tok in priority_tokens):
                    queue.appendleft(href)
                else:
                    queue.append(href)

        for tag in soup(["script", "style", "noscript", "svg"]):
            tag.decompose()

        text = " ".join(soup.get_text(separator=" ", strip=True).split())
        lower_text = text.lower()

        for kw in STRONG_ECOM_PHRASES:
            if kw in lower_text:
                strong_hits.add(kw)
        for kw in SUPPORT_ECOM_PHRASES:
            if kw in lower_text:
                support_hits.add(kw)

        for match in PRICE_PATTERN.findall(text):
            if len(prices_found) < 40 and match not in prices_found:
                prices_found.append(match)

        pages.append({"url": final_url, "title": title[:120], "text": text[:4500]})

    # Compute strict structural e-commerce score
    score = 0
    if all_products:
        score += 40
    if len(commerce_links) >= 1:
        score += 25
    if len(strong_hits) >= 2:
        score += 20
    elif len(strong_hits) == 1:
        score += 10
    if len(prices_found) >= 3:
        score += 10
    if support_hits:
        score += 5
    score = min(score, 100)

    dedup_products: list[dict[str, Any]] = []
    seen_names: set[str] = set()
    for prod in all_products:
        key = prod["name"].lower()
        if key not in seen_names:
            seen_names.add(key)
            dedup_products.append(prod)

    return {
        "root_url": start_url,
        "domain": base_domain,
        "pages_crawled": len(pages),
        "pages": pages,
        "products": dedup_products[:25],
        "prices_sample": prices_found[:15],
        "strong_hits": sorted(strong_hits),
        "support_hits": sorted(support_hits),
        "commerce_links": sorted(commerce_links),
        "heuristic_score": score,
    }


def verify_ecommerce_strict(
    client: Groq, model: str, crawl_data: dict[str, Any]
) -> dict[str, Any]:
    """Strict e-commerce gate: blocks sports/news/media sites and requires real store signals."""
    domain = crawl_data["domain"]
    if any(domain == d or domain.endswith(f".{d}") or d in domain for d in NON_ECOM_DOMAINS):
        return {
            "is_ecommerce": False,
            "confidence": 5,
            "store_type": "Sports / Media Site",
            "reason": "Domain matches a non-e-commerce sports, news, or reference site.",
        }

    has_store_signals = (
        len(crawl_data["products"]) > 0
        or len(crawl_data["commerce_links"]) >= 1
        or len(crawl_data["strong_hits"]) >= 2
    )

    snippet = "\n\n".join(
        f"[{p['title']} — {p['url']}]\n{p['text'][:1200]}"
        for p in crawl_data["pages"][:4]
    )
    prompt = (
        "Classify whether this website is an actual E-COMMERCE STORE where customers buy products "
        "(NOT a sports portal, live score site, news outlet, blog, wiki, or video site).\n"
        "Respond ONLY with JSON:\n"
        '{"is_ecommerce": true/false, "confidence": 0-100, "store_type": "short label", "reason": "short reason"}\n\n'
        f"Domain: {domain}\n"
        f"Heuristic Score: {crawl_data['heuristic_score']}\n"
        f"JSON-LD Products: {len(crawl_data['products'])}\n"
        f"Commerce Paths: {', '.join(crawl_data['commerce_links'][:8]) or 'None'}\n"
        f"Strong Cart/Stock Phrases: {', '.join(crawl_data['strong_hits'][:8]) or 'None'}\n"
        f"Excerpt:\n{snippet[:3200]}"
    )

    resp = client.chat.completions.create(
        model=model,
        messages=[{"role": "user", "content": prompt}],
        temperature=0.0,
        max_tokens=220,
    )
    content = (resp.choices[0].message.content or "").strip()
    llm_says_ecom = False
    llm_conf = crawl_data["heuristic_score"]
    store_type = "Non-Store Website"
    reason = "No verified storefront signals detected."

    match = re.search(r"\{.*\}", content, flags=re.DOTALL)
    if match:
        try:
            parsed = json.loads(match.group(0))
            llm_says_ecom = bool(parsed.get("is_ecommerce", False))
            llm_conf = max(0, min(100, int(parsed.get("confidence", llm_conf))))
            store_type = (str(parsed.get("store_type") or "").strip() or "Website")[:36]
            reason = (str(parsed.get("reason") or "").strip() or reason)[:160]
        except Exception:
            pass

    # Hard verification rule: both LLM and structural store evidence must pass
    is_verified = llm_says_ecom and has_store_signals and crawl_data["heuristic_score"] >= 25
    if not is_verified:
        final_conf = min(llm_conf, crawl_data["heuristic_score"], 25)
        if store_type.lower() in ("e-commerce store", "ecommerce", "online store", "website"):
            store_type = "Non-Commerce Site"
        if not has_store_signals:
            reason = "Rejected: no product schema, cart/checkout paths, or purchase signals found."
    else:
        final_conf = max(crawl_data["heuristic_score"], min(llm_conf, 99))

    return {
        "is_ecommerce": is_verified,
        "confidence": final_conf,
        "store_type": store_type,
        "reason": reason,
    }


def build_system_prompt(crawl_data: dict[str, Any], verification: dict[str, Any]) -> str:
    products_block = (
        json.dumps(crawl_data["products"][:15], indent=2)
        if crawl_data["products"]
        else "No structured JSON-LD product cards extracted; rely on page excerpts."
    )
    pages_block = "\n\n---\n\n".join(
        f"PAGE: {p['title']}\nURL: {p['url']}\nCONTENT: {p['text'][:2200]}"
        for p in crawl_data["pages"]
    )
    return (
        "You are ShopSense AI, a grounded e-commerce shopping assistant for "
        f"{crawl_data['root_url']} (Store Type: {verification['store_type']}).\n"
        "Answer only using the crawled store data. Cite page URLs when possible. "
        "If stock, price, or warranty/guarantee details are missing, say "
        "'Not specified in the crawled pages'.\n\n"
        f"STRUCTURED PRODUCTS:\n{products_block}\n\n"
        f"SAMPLE PRICES: {', '.join(crawl_data['prices_sample']) or 'None detected'}\n\n"
        f"CRAWLED PAGES:\n{pages_block}"
    )


# ---------------------------------------------------------------------------
# Collapsible Sidebar (API Key + Model Only)
# ---------------------------------------------------------------------------
with st.sidebar:
    st.header("⚙️ Groq Settings")
    env_key = os.getenv("GROQ_API_KEY", "")
    api_key_input = st.text_input(
        "Groq API Key",
        value=env_key,
        type="password",
        placeholder="gsk_...",
    )
    model_id = st.selectbox("Model", options=DEFAULT_MODELS, index=0)

    st.divider()
    if st.button("🗑️ Reset Store & Chat", use_container_width=True):
        for key in ("crawl_data", "verification", "messages", "active_url"):
            st.session_state.pop(key, None)
        st.rerun()

# ---------------------------------------------------------------------------
# Main Hero & URL Analyzer
# ---------------------------------------------------------------------------
st.markdown(
    """
    <div class="hero-card">
        <h1>🛍️ ShopSense AI</h1>
        <p>Strict e-commerce URL validator, product/policy extractor, and grounded shopping chat agent.</p>
    </div>
    """,
    unsafe_allow_html=True,
)

col_url, col_btn = st.columns([5, 1.3], vertical_alignment="bottom")
with col_url:
    url_input = st.text_input(
        "E-Commerce Website URL",
        value=st.session_state.get("active_url", ""),
        placeholder="https://example-store.com",
        label_visibility="collapsed",
    )
with col_btn:
    analyze_clicked = st.button("Analyze Store", type="primary", use_container_width=True)

if analyze_clicked:
    if not api_key_input.strip():
        st.error("Please enter your **Groq API Key** in the sidebar before analyzing.")
    else:
        valid_url, normalized_url, url_msg = normalize_and_validate_url(url_input)
        if not valid_url:
            st.error(f"Invalid URL: {url_msg}")
        else:
            with st.status("Validating URL & checking e-commerce signals...", expanded=True) as status:
                try:
                    crawl_data = crawl_store(normalized_url, max_pages=DEFAULT_MAX_PAGES)
                    client = Groq(api_key=api_key_input.strip())
                    verification = verify_ecommerce_strict(client, model_id, crawl_data)

                    st.session_state["active_url"] = normalized_url
                    st.session_state["crawl_data"] = crawl_data
                    st.session_state["verification"] = verification
                    st.session_state["messages"] = []
                    status.update(label="Analysis complete.", state="complete", expanded=False)
                except Exception as exc:
                    status.update(label="Analysis failed", state="error")
                    st.error(f"Could not analyze website: {exc}")

# ---------------------------------------------------------------------------
# Verification Result & Gated Chat
# ---------------------------------------------------------------------------
crawl_data = st.session_state.get("crawl_data")
verification = st.session_state.get("verification")

if crawl_data and verification:
    verified = verification["is_ecommerce"]
    badge_html = (
        '<span class="badge-ok">✓ E-Commerce Verified</span>'
        if verified
        else '<span class="badge-bad">✕ Not an E-Commerce Store</span>'
    )
    st.markdown(
        f"**Target:** `{crawl_data['root_url']}` &nbsp; {badge_html} &nbsp; "
        f"<span style='color:#cbd5e1;'>{verification['reason']}</span>",
        unsafe_allow_html=True,
    )

    m1, m2, m3, m4 = st.columns(4)
    metrics = [
        ("Pages Crawled", str(crawl_data["pages_crawled"])),
        ("JSON-LD Products", str(len(crawl_data["products"]))),
        ("E-Com Confidence", f"{verification['confidence']}%"),
        ("Store Type", verification["store_type"]),
    ]
    for col, (label, val) in zip((m1, m2, m3, m4), metrics):
        col.markdown(
            f'<div class="metric-box"><div class="metric-label">{label}</div>'
            f'<div class="metric-value">{val}</div></div>',
            unsafe_allow_html=True,
        )

    st.markdown("")

    if not verified:
        st.error(
            "Chat is blocked because this site did not pass e-commerce verification "
            "(for example, sports, news, or informational sites are rejected). "
            "Please enter a real online store URL."
        )
    else:
        chat_tab, data_tab = st.tabs(["💬 Chat with Store Agent", "📦 Extracted Signals & Pages"])

        with chat_tab:
            quick_prompts = [
                "Which products are listed and what are their prices?",
                "Is there any warranty, guarantee, or return policy mentioned?",
                "Which items appear in stock vs. out of stock?",
            ]
            q_cols = st.columns(len(quick_prompts))
            selected_quick = None
            for col, qp in zip(q_cols, quick_prompts):
                if col.button(qp, use_container_width=True):
                    selected_quick = qp

            messages = st.session_state.setdefault("messages", [])
            for msg in messages:
                with st.chat_message(msg["role"]):
                    st.markdown(msg["content"])

            user_prompt = st.chat_input("Ask anything about products, prices, stock, or guarantees...")
            prompt_to_send = user_prompt or selected_quick

            if prompt_to_send:
                if not api_key_input.strip():
                    st.error("Please enter your **Groq API Key** in the sidebar.")
                else:
                    messages.append({"role": "user", "content": prompt_to_send})
                    with st.chat_message("user"):
                        st.markdown(prompt_to_send)

                    system_prompt = build_system_prompt(crawl_data, verification)
                    api_messages = [{"role": "system", "content": system_prompt}] + [
                        {"role": m["role"], "content": m["content"]} for m in messages
                    ]

                    with st.chat_message("assistant"):
                        placeholder = st.empty()
                        full_response = ""
                        try:
                            client = Groq(api_key=api_key_input.strip())
                            stream = client.chat.completions.create(
                                model=model_id,
                                messages=api_messages,
                                temperature=DEFAULT_TEMPERATURE,
                                max_tokens=1200,
                                stream=True,
                            )
                            for chunk in stream:
                                delta = chunk.choices[0].delta.content or ""
                                full_response += delta
                                placeholder.markdown(full_response + "▌")
                            placeholder.markdown(full_response)
                            messages.append({"role": "assistant", "content": full_response})
                        except Exception as exc:
                            err_msg = f"Groq API error: {exc}"
                            placeholder.error(err_msg)
                            messages.append({"role": "assistant", "content": err_msg})

        with data_tab:
            if crawl_data["products"]:
                st.subheader("Structured Products (JSON-LD)")
                st.dataframe(crawl_data["products"], use_container_width=True, hide_index=True)
            else:
                st.info("No JSON-LD product schema was found; the agent uses crawled page text.")

            st.subheader("Detected Signals")
            st.write("**Commerce Paths:**", ", ".join(crawl_data["commerce_links"]) or "None")
            st.write("**Cart/Stock Phrases:**", ", ".join(crawl_data["strong_hits"]) or "None")
            st.write("**Prices:**", ", ".join(crawl_data["prices_sample"]) or "None")

            st.subheader("Crawled Pages")
            for p in crawl_data["pages"]:
                with st.expander(f"{p['title']} — {p['url']}"):
                    st.write(p["text"][:1500])
