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
from bs4 import BeautifulSoup
from groq import Groq

# ---------------------------------------------------------------------------
# Page Config & Responsive Styling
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
        border: 1px solid rgba(255, 255, 255, 0.12);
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
        background: #f8fafc;
        border: 1px solid #e2e8f0;
        border-radius: 12px;
        padding: 0.85rem 1rem;
    }
    .metric-label {
        font-size: 0.78rem;
        text-transform: uppercase;
        letter-spacing: 0.05em;
        color: #64748b;
        font-weight: 600;
    }
    .metric-value {
        font-size: 1.25rem;
        font-weight: 700;
        color: #0f172a;
        margin-top: 0.15rem;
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
    .badge-warn {
        display: inline-block;
        background: #fef3c7;
        color: #92400e;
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

ECOM_KEYWORDS = {
    "add to cart",
    "buy now",
    "checkout",
    "shopping cart",
    "in stock",
    "out of stock",
    "sold out",
    "sku",
    "wishlist",
    "warranty",
    "guarantee",
    "return policy",
    "refund",
    "shipping",
    "cash on delivery",
    "subtotal",
    "variants",
}

PRICE_PATTERN = re.compile(
    r"(?:PKR|Rs\.?|USD|\$|EUR|€|GBP|£|AED|SAR)\s?\d[\d,]*(?:\.\d{1,2})?",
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
    """Validate standard web URL syntax and block private/loopback targets."""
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


def crawl_store(start_url: str, max_pages: int = 8) -> dict[str, Any]:
    base_parsed = urlparse(start_url)
    base_domain = (base_parsed.hostname or "").lower()

    visited: set[str] = set()
    queue: deque[str] = deque([start_url])
    pages: list[dict[str, Any]] = []
    all_products: list[dict[str, Any]] = []
    prices_found: list[str] = []
    keyword_hits: set[str] = set()
    priority_links: list[str] = []

    priority_tokens = (
        "product",
        "item",
        "shop",
        "collection",
        "cart",
        "checkout",
        "warranty",
        "guarantee",
        "return",
        "refund",
        "shipping",
        "faq",
        "policy",
    )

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
        title = (soup.title.string.strip() if soup.title and soup.title.string else final_url)

        # Extract JSON-LD products before stripping scripts
        page_products = extract_json_ld_products(soup, final_url)
        all_products.extend(page_products)

        # Discover same-domain links
        for a in soup.find_all("a", href=True):
            href = urljoin(final_url, a["href"].split("#")[0].strip())
            p = urlparse(href)
            if p.scheme not in ("http", "https"):
                continue
            if (p.hostname or "").lower() != base_domain:
                continue
            if href not in visited and href not in queue:
                if any(tok in href.lower() for tok in priority_tokens):
                    priority_links.append(href)
                    queue.appendleft(href)
                else:
                    queue.append(href)

        for tag in soup(["script", "style", "noscript", "svg"]):
            tag.decompose()

        text = " ".join(soup.get_text(separator=" ", strip=True).split())
        lower_text = text.lower()

        for kw in ECOM_KEYWORDS:
            if kw in lower_text:
                keyword_hits.add(kw)

        for match in PRICE_PATTERN.findall(text):
            if len(prices_found) < 40 and match not in prices_found:
                prices_found.append(match)

        pages.append(
            {
                "url": final_url,
                "title": title[:120],
                "text": text[:4500],
            }
        )

    # Heuristic + signal scoring for e-commerce detection
    heuristic_score = 0
    if len(all_products) > 0:
        heuristic_score += 45
    if len(prices_found) >= 2:
        heuristic_score += 25
    if any(k in keyword_hits for k in ("add to cart", "buy now", "checkout", "shopping cart")):
        heuristic_score += 20
    if any(k in keyword_hits for k in ("in stock", "out of stock", "sold out", "warranty", "return policy")):
        heuristic_score += 10
    if any(tok in link.lower() for link in priority_links for tok in ("product", "cart", "checkout")):
        heuristic_score += 10

    heuristic_score = min(heuristic_score, 100)

    # Deduplicate products by name
    dedup_products: list[dict[str, Any]] = []
    seen_names: set[str] = set()
    for prod in all_products:
        key = prod["name"].lower()
        if key not in seen_names:
            seen_names.add(key)
            dedup_products.append(prod)

    return {
        "root_url": start_url,
        "pages_crawled": len(pages),
        "pages": pages,
        "products": dedup_products[:25],
        "prices_sample": prices_found[:15],
        "keyword_hits": sorted(keyword_hits),
        "heuristic_score": heuristic_score,
    }


def verify_ecommerce_with_groq(
    client: Groq, model: str, crawl_data: dict[str, Any]
) -> dict[str, Any]:
    """Use Groq to confirm whether the crawled site is an e-commerce store."""
    snippet = "\n\n".join(
        f"[{p['title']} — {p['url']}]\n{p['text'][:1200]}"
        for p in crawl_data["pages"][:4]
    )
    prompt = (
        "You are an e-commerce classifier. Based on the crawled pages and signals below, "
        "determine if this website is an e-commerce store where customers browse products, "
        "prices, stock, or policies.\n"
        "Respond ONLY with valid JSON: "
        '{"is_ecommerce": true/false, "confidence": 0-100, "store_type": "string", "reason": "short string"}\n\n'
        f"Heuristic Score: {crawl_data['heuristic_score']}\n"
        f"Detected JSON-LD Products: {len(crawl_data['products'])}\n"
        f"Keyword Hits: {', '.join(crawl_data['keyword_hits'][:12])}\n"
        f"Excerpt:\n{snippet[:3500]}"
    )

    resp = client.chat.completions.create(
        model=model,
        messages=[{"role": "user", "content": prompt}],
        temperature=0.1,
        max_tokens=250,
    )
    content = (resp.choices[0].message.content or "").strip()
    json_match = re.search(r"\{.*\}", content, flags=re.DOTALL)
    if json_match:
        try:
            parsed = json.loads(json_match.group(0))
            return {
                "is_ecommerce": bool(parsed.get("is_ecommerce", False)),
                "confidence": int(parsed.get("confidence", crawl_data["heuristic_score"])),
                "store_type": str(parsed.get("store_type", "Website")),
                "reason": str(parsed.get("reason", "Classified from page signals.")),
            }
        except Exception:
            pass

    is_ecom = crawl_data["heuristic_score"] >= 30
    return {
        "is_ecommerce": is_ecom,
        "confidence": crawl_data["heuristic_score"],
        "store_type": "E-Commerce Store" if is_ecom else "General Website",
        "reason": "Fallback heuristic classification.",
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
        f"{crawl_data['root_url']} (Detected Type: {verification['store_type']}).\n"
        "Answer customer questions about product availability, pricing, discounts, "
        "warranties/guarantees, shipping, returns, and comparisons.\n"
        "Rules:\n"
        "1. Ground every claim in the crawled store data below; cite the exact page URL when possible.\n"
        "2. If stock status, exact price, or warranty/guarantee terms are missing from the crawled data, "
        "explicitly say 'Not specified in the crawled pages' instead of guessing.\n"
        "3. Use concise bullet points or comparison tables when comparing items.\n\n"
        f"STRUCTURED PRODUCTS:\n{products_block}\n\n"
        f"SAMPLE PRICES: {', '.join(crawl_data['prices_sample']) or 'None detected'}\n\n"
        f"CRAWLED PAGES:\n{pages_block}"
    )


# ---------------------------------------------------------------------------
# Sidebar: Groq API Configuration
# ---------------------------------------------------------------------------
with st.sidebar:
    st.header("⚙️ Groq API Settings")
    env_key = os.getenv("GROQ_API_KEY", "")
    api_key_input = st.text_input(
        "Groq API Key",
        value=env_key,
        type="password",
        placeholder="gsk_...",
        help="Enter your Groq API key (or set GROQ_API_KEY in your environment).",
    )

    selected_model = st.selectbox("Model", options=DEFAULT_MODELS, index=0)
    custom_model = st.text_input(
        "Custom Model ID (optional)",
        placeholder="Leave blank to use selected model",
    )
    model_id = custom_model.strip() or selected_model

    temperature = st.slider("Temperature", min_value=0.0, max_value=1.0, value=0.25, step=0.05)
    max_pages = st.slider("Max Pages to Crawl", min_value=2, max_value=15, value=6, step=1)
    allow_override = st.checkbox(
        "Allow chat even if e-commerce check is uncertain",
        value=False,
    )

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
        <p>Validate any e-commerce URL, extract products, prices, stock &amp; warranty signals, and chat with a grounded shopping agent.</p>
    </div>
    """,
    unsafe_allow_html=True,
)

col_url, col_btn = st.columns([5, 1.3], vertical_alignment="bottom")
with col_url:
    url_input = st.text_input(
        "E-Commerce Website URL",
        value=st.session_state.get("active_url", ""),
        placeholder="https://example-store.com or store.pk",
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
            with st.status("Analyzing website & validating e-commerce signals...", expanded=True) as status:
                try:
                    st.write(f"1. Validated URL format: `{normalized_url}`")
                    st.write(f"2. Crawling up to **{max_pages}** store pages...")
                    crawl_data = crawl_store(normalized_url, max_pages=max_pages)

                    st.write("3. Verifying e-commerce structure with Groq...")
                    client = Groq(api_key=api_key_input.strip())
                    verification = verify_ecommerce_with_groq(client, model_id, crawl_data)

                    st.session_state["active_url"] = normalized_url
                    st.session_state["crawl_data"] = crawl_data
                    st.session_state["verification"] = verification
                    st.session_state["messages"] = []
                    status.update(label="Store analysis complete!", state="complete", expanded=False)
                except Exception as exc:
                    status.update(label="Analysis failed", state="error")
                    st.error(f"Could not analyze website: {exc}")

# ---------------------------------------------------------------------------
# Store Snapshot & Chat Interface
# ---------------------------------------------------------------------------
crawl_data = st.session_state.get("crawl_data")
verification = st.session_state.get("verification")

if crawl_data and verification:
    is_ecom = verification["is_ecommerce"] or crawl_data["heuristic_score"] >= 35
    badge_html = (
        '<span class="badge-ok">✓ E-Commerce Verified</span>'
        if is_ecom
        else '<span class="badge-warn">⚠ Low E-Commerce Confidence</span>'
    )
    st.markdown(
        f"**Target:** `{crawl_data['root_url']}` &nbsp; {badge_html} &nbsp; "
        f"<small style='color:#475569;'>{verification['reason']}</small>",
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

    if not is_ecom and not allow_override:
        st.warning(
            "This site does not strongly look like an e-commerce store. "
            "Try another store URL, or enable **Allow chat even if e-commerce check is uncertain** in the sidebar."
        )
    else:
        chat_tab, data_tab = st.tabs(["💬 Chat with Store Agent", "📦 Extracted Signals & Pages"])

        with chat_tab:
            st.caption("Ask about product availability, pricing, discounts, warranty/guarantee terms, or returns.")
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
                                temperature=temperature,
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

            st.subheader("Sample Prices & Signals")
            st.write("**Prices:**", ", ".join(crawl_data["prices_sample"]) or "None detected")
            st.write("**Keywords:**", ", ".join(crawl_data["keyword_hits"]) or "None detected")

            st.subheader("Crawled Pages")
            for p in crawl_data["pages"]:
                with st.expander(f"{p['title']} — {p['url']}"):
                    st.write(p["text"][:1500])
