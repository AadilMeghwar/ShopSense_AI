# Product Requirements Document (PRD)
## ShopSense AI — Autonomous E-Commerce Store Analyzer & Shopping Agent

**Project:** ShopSense AI  
**Project type:** Agentic AI / E-Commerce Assistant  
**Program:** PAKANGEL GenAI & Agentic AI Cohort 12  
**Document status:** MVP Product Requirements  
**Repository:** https://github.com/AadilMeghwar/ShopSense_AI

---

## 1. Product Overview

ShopSense AI is an AI-powered shopping assistant that turns an e-commerce website URL into a conversational source of store and product information.

A user enters an online store URL, and the application validates the URL, crawls relevant pages, extracts available product and store information, and checks whether the website appears to be a genuine e-commerce store. Once the store passes verification, users can ask natural-language questions about products, prices, stock availability, warranties, and return policies.

The AI assistant uses the information collected from the website to generate helpful answers. Where available, answers should be supported by direct source-page references so users can check the original information.

## 2. Problem Statement

Online shoppers often need to visit multiple pages to find basic information about a product or store. Product details, prices, stock indicators, warranty information, and return policies may be spread across product pages, FAQs, and policy pages.

Traditional keyword search can also make it difficult for users to ask questions naturally or compare information efficiently. This creates extra effort and uncertainty during the shopping process.

ShopSense AI addresses this problem by bringing relevant store information into one interface and allowing users to explore it through conversational questions.

## 3. Product Goals

The MVP aims to:

1. Allow users to submit an e-commerce website URL for analysis.
2. Validate the submitted URL and apply safeguards before fetching website content.
3. Crawl a limited number of relevant pages within the same store domain.
4. Extract structured product information when JSON-LD product data is available.
5. Collect useful page text and e-commerce signals, including product, price, stock, warranty, and return-policy information when present.
6. Verify whether the submitted website is an e-commerce store before enabling the shopping chat.
7. Provide a conversational AI interface powered by the Groq API.
8. Ground responses in the crawled store information and provide source references where supported.
9. Make the extracted information visible so users can review what the system found.

## 4. Target Users

- Online shoppers who want to find product and store information quickly.
- Users who prefer asking questions in natural language instead of searching through multiple pages.
- Shoppers who want to review available product details, prices, stock information, and store policies before making a purchase.

## 5. Core User Journey

1. The user opens the ShopSense AI application.
2. The user enters an e-commerce store URL.
3. The user provides a Groq API key through the application sidebar, if one is not already configured.
4. The user selects **Analyze Store**.
5. The application validates the URL and checks whether it is safe to access.
6. The application crawls relevant pages and extracts available product and store information.
7. The application evaluates whether the website is an e-commerce store.
8. If verification succeeds, the user can open the store chat and ask questions.
9. The AI agent responds using the collected store information.
10. The user can inspect extracted products, detected signals, and crawled pages in the results area.

If the website fails e-commerce verification, the application displays the verification result and keeps the chat unavailable for that website.

## 6. Functional Requirements

### FR-01: Store URL Input
- The application shall provide an input field for an e-commerce website URL.
- The user shall be able to start analysis using the **Analyze Store** action.
- Empty or invalid URL submissions shall produce a clear validation message.

### FR-02: URL Validation and Safety
- The application shall normalize and validate the submitted URL before making requests.
- The application shall restrict requests to supported web protocols.
- The application shall check resolved IP addresses and reject unsafe network targets to reduce server-side request forgery (SSRF) risk.
- Crawling shall remain restricted to the submitted store's domain.

### FR-03: Store Crawling
- The application shall fetch HTML pages from the submitted store.
- The crawler shall prioritize relevant commerce and support paths, such as product, shop, collection, cart, checkout, warranty, return, and FAQ pages.
- The MVP shall use a limited crawl scope to control execution time and resource usage.
- Pages that cannot be fetched shall be skipped where possible without unnecessarily terminating the complete crawl.

### FR-04: Product and Information Extraction
- The application shall parse JSON-LD structured data when available.
- It shall extract available product fields, such as product names, prices, and offer details when present in the source data.
- It shall also collect readable page text and detectable e-commerce signals.
- Missing structured data shall not prevent the application from using relevant crawled page text.

### FR-05: E-Commerce Verification
- The application shall evaluate collected website signals to determine whether the submitted site is an e-commerce store.
- The verification result shall include a status, confidence information, store type, and an explanation.
- The chat feature shall be enabled only when the website passes e-commerce verification.
- Non-commerce websites, such as general news or informational sites, shall be rejected for shopping chat.

### FR-06: Conversational Shopping Assistant
- Verified users shall be able to ask questions in natural language.
- The assistant shall support questions about products, prices, stock status, warranties, guarantees, and return policies, subject to information being available on the crawled pages.
- The assistant shall use the collected website information as its context.
- Responses shall be streamed to the interface for a more responsive experience.
- The application shall retain the current conversation during the active session.

### FR-07: Source References and Reliable Responses
- The assistant should provide direct source-page references when the relevant source URL is available.
- The assistant shall not present unavailable information as confirmed fact.
- If the crawled pages do not contain an answer, the assistant should clearly communicate that the information was not found.
- Users should be able to use source references to review the original store content.

### FR-08: Analysis Results
- The application shall display the analyzed store URL and verification status.
- It shall show useful analysis metrics, including pages crawled, JSON-LD products found, e-commerce confidence, and detected store type.
- It shall provide a results area for structured products, detected commerce signals, prices, and crawled pages.

### FR-09: API Key and Session Controls
- The application shall allow the user to enter a Groq API key through a password-style sidebar input.
- The application may read a key from the `GROQ_API_KEY` environment variable.
- The interface shall provide a control to reset the current store analysis and chat session.
- API keys must not be committed to the public repository.

## 7. Non-Functional Requirements

### Performance
- The application should provide progress feedback during store validation and crawling.
- The crawler should operate within the configured page limit.
- AI responses should stream to the interface when supported by the API.

### Security
- URL validation and IP checks should be applied before fetching external content.
- Crawling should be limited to the submitted store domain.
- API keys should be handled as secrets and excluded from source control.
- The application should handle invalid URLs, request failures, and API errors without exposing secrets.

### Usability
- The interface should make the URL submission and analysis process easy to understand.
- Verification outcomes and errors should be clearly communicated.
- Extracted data should be available for inspection.
- Users should be able to ask questions without knowing the website's internal page structure.

### Reliability
- Missing JSON-LD data should not automatically cause the analysis to fail.
- Individual page-fetch failures should be handled where possible.
- The system should distinguish between information found on the website and information that is unavailable.

### Maintainability
- The application should use clearly organized Python code and a dependency file.
- Configuration values, including crawl limits and supported AI models, should be maintainable.

## 8. MVP Scope

### Included in the MVP
- URL submission and validation.
- Basic SSRF-oriented URL/IP safeguards.
- Same-domain website crawling with a limited page count.
- HTML parsing using BeautifulSoup.
- JSON-LD product extraction.
- E-commerce website verification.
- Groq-powered conversational chat.
- Streaming AI responses.
- Display of extracted products, detected signals, and crawled pages.
- Session reset functionality.

### Outside the Current MVP Scope
The following are not considered guaranteed MVP capabilities unless implemented and tested separately:

- Completing purchases or processing payments.
- Managing user accounts, profiles, or order histories.
- Real-time inventory synchronization with a store's internal systems.
- Guaranteed access to information hidden behind login pages.
- Full support for JavaScript-rendered or heavily dynamic websites.
- Exhaustive crawling of every page on a large store.
- Guaranteed product comparison across multiple stores.
- Automatic checkout or transaction execution.

## 9. Technology Stack

| Component | Technology | Purpose |
|---|---|---|
| Programming language | Python | Application logic and processing |
| User interface | Streamlit | Web application interface |
| AI service | Groq API | E-commerce verification and conversational responses |
| HTML parsing | BeautifulSoup4 | HTML content extraction |
| HTTP requests | Requests | Fetching website pages |
| Structured data | JSON-LD | Extracting product information when published by a store |
| Source control | Git and GitHub | Version control and collaboration |
| Deployment | Cloud hosting | Making the application accessible online |

## 10. Key Use Cases

### Use Case 1: Analyze an Online Store
**Actor:** Shopper  
**Precondition:** The application is available and a valid Groq API key is configured.  
**Main flow:** The shopper enters a store URL and selects **Analyze Store**. The system validates the URL, crawls relevant pages, extracts available information, and displays the analysis result.  
**Alternative flow:** If the URL is invalid, inaccessible, or unsafe, the application displays an error and does not proceed with normal analysis.

### Use Case 2: Verify a Store
**Actor:** ShopSense AI  
**Main flow:** The system evaluates extracted website content and commerce signals. It displays the verification result and enables chat only for a verified e-commerce website.  
**Alternative flow:** If the site does not pass verification, the system blocks the shopping chat and explains the result.

### Use Case 3: Ask a Product Question
**Actor:** Shopper  
**Precondition:** A store has passed e-commerce verification.  
**Main flow:** The shopper asks a question about a product, price, stock status, warranty, or return policy. The AI assistant uses the collected website information to generate a response and provides source references where available.  
**Alternative flow:** If the information is missing from the crawled content, the assistant communicates that it could not find the information.

### Use Case 4: Review Extracted Information
**Actor:** Shopper  
**Main flow:** The shopper opens the extracted-data area to review structured products, detected commerce signals, prices, and crawled pages.

## 11. Acceptance Criteria

The MVP is considered ready for demonstration when:

- [ ] A user can enter a store URL and start analysis.
- [ ] Invalid or unsafe URLs are rejected with a clear message.
- [ ] The crawler fetches relevant pages within its configured limit.
- [ ] The system extracts JSON-LD product information when it exists.
- [ ] The system can use page text when structured product data is unavailable.
- [ ] The application displays an e-commerce verification result.
- [ ] Chat is available for verified e-commerce websites only.
- [ ] Users can ask natural-language questions about available store information.
- [ ] AI responses appear through streaming.
- [ ] The results area displays extracted products, detected signals, and crawled pages.
- [ ] Missing information is not presented as confirmed information.
- [ ] The current analysis and chat can be reset.
- [ ] No private API key is included in the public repository.

## 12. Risks and Constraints

| Risk / Constraint | Potential Impact | Mitigation |
|---|---|---|
| Website blocks automated requests | Some pages may not be available | Show clear errors and continue with accessible pages where possible |
| Product data is missing or incomplete | Product details may be limited | Use page text as a fallback and indicate missing information |
| Dynamic JavaScript-based websites | Content may not appear in fetched HTML | Clearly communicate current crawling limitations |
| Incorrect store classification | A website may be accepted or rejected incorrectly | Combine website signals with AI-based verification |
| AI-generated inaccurate responses | Users may receive misleading information | Ground responses in crawled content and state when information is unavailable |
| API limits or service outages | Analysis or chat may fail | Display useful error messages and allow retry |
| Unsafe URL targets | Server-side network exposure | Validate URLs and resolved IP addresses before fetching |

## 13. Success Measures

The MVP should be evaluated using the following measures:

- Successful analysis of supported e-commerce websites.
- Correct identification of non-e-commerce websites in test cases.
- Availability and usefulness of extracted product information.
- Relevance of answers to questions about the crawled store.
- Presence and usefulness of source references.
- Clear handling of missing data, invalid URLs, and API failures.
- A smooth end-to-end demonstration from URL submission to conversational answers.

## 14. Future Enhancements

Potential future improvements include:

- More robust support for JavaScript-rendered websites.
- Improved product comparison and filtering.
- Better extraction of stock, warranty, and return-policy details.
- More comprehensive source citations at the product or statement level.
- Multi-store comparison in one conversation.
- User accounts and saved store analyses.
- More detailed crawling controls and analysis history.
- Additional AI provider support and improved operational monitoring.

These are possible future directions and are not commitments for the current MVP.

## 15. Team

| Team Member | Contribution |
|---|---|
| Aadil Meghwar | Project development |
| Noor Amina Bhutto | Documentation |
| Kanwal Parveen Channa | Deployment and presentation |

## 16. Project Repository

Source code and project updates:

[ShopSense AI — GitHub Repository](https://github.com/AadilMeghwar/ShopSense_AI)

---

**Document purpose:** This PRD describes the problem, goals, user journey, functional and non-functional requirements, MVP boundaries, and evaluation criteria for ShopSense AI. It is intended to guide the project team and help reviewers understand what the MVP is designed to deliver.
