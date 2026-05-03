import streamlit as st
from urllib.parse import quote_plus

from school_lookup import evaluate_school, build_source_links

st.set_page_config(
    page_title="Medical School Scoring App",
    page_icon="🩺",
    layout="wide",
)

st.title("🩺 Medical School Scoring App")
st.caption(
    "Type a medical school name and the app will try to gather public web evidence and return an academic-strength score and confidence score."
)

with st.expander("What this app currently does"):
    st.markdown(
        """
        - Searches public ranking pages for **U.S. News Best Global Universities**, **U.S. News Clinical Medicine**,
          **QS Medicine**, and **THE Medical & Health**.
        - Queries the official **NCBI PubMed E-utilities API** for a simple research-footprint estimate.
        - Resolves a likely **parent university** when you enter a school/faculty/college of medicine name.
        - Produces an **overall academic-strength score** and a **confidence score** based on data coverage.

        **Important limitation:** this MVP focuses on public academic-strength signals. It does **not** yet fully automate
        school-specific U.S.-pathway checks such as WDOMS/ECFMG sponsor-note verification.
        """
    )

col1, col2 = st.columns([3, 1])
with col1:
    school_name = st.text_input(
        "Medical school name",
        placeholder="e.g., University of Hong Kong / American University of Antigua College of Medicine",
    )
with col2:
    country = st.text_input("Country (optional)", placeholder="e.g., Hong Kong")

run = st.button("Evaluate school", type="primary", use_container_width=True)

if run:
    if not school_name.strip():
        st.warning("Please enter a medical school name.")
        st.stop()

    with st.spinner("Searching ranking pages and public sources..."):
        result = evaluate_school(school_name=school_name, country=country or None)

    top1, top2, top3 = st.columns(3)
    top1.metric("Overall academic-strength score", result["overall_score_display"])
    top2.metric("Confidence score", result["confidence_score_display"])
    top3.metric("Matched entity", result["matched_entity"])

    status_cols = st.columns(2)
    with status_cols[0]:
        st.subheader("Interpretation")
        st.info(result["interpretation"])
    with status_cols[1]:
        st.subheader("Coverage summary")
        st.write(result["coverage_summary"])

    st.subheader("Category breakdown")
    b1, b2 = st.columns(2)
    with b1:
        st.progress(result["external_rankings_score"] / 100 if result["external_rankings_score"] is not None else 0)
        st.write(f"External rankings signal: **{result['external_rankings_score_display']}**")

        st.progress(result["research_score"] / 100 if result["research_score"] is not None else 0)
        st.write(f"Research footprint signal: **{result['research_score_display']}**")
    with b2:
        st.progress(result["match_quality_score"] / 100 if result["match_quality_score"] is not None else 0)
        st.write(f"Name / parent-university match quality: **{result['match_quality_score_display']}**")

        st.progress(result["data_completeness_score"] / 100 if result["data_completeness_score"] is not None else 0)
        st.write(f"Data completeness signal: **{result['data_completeness_score_display']}**")

    st.subheader("External ranking lookups")
    r1, r2 = st.columns(2)
    with r1:
        st.markdown(f"**U.S. News Best Global Universities:** {result['rankings']['usnews_global']['display']}")
        st.caption(result['rankings']['usnews_global']['note'])
        st.markdown(f"**U.S. News Clinical Medicine:** {result['rankings']['usnews_clinical']['display']}")
        st.caption(result['rankings']['usnews_clinical']['note'])
    with r2:
        st.markdown(f"**QS Medicine:** {result['rankings']['qs_medicine']['display']}")
        st.caption(result['rankings']['qs_medicine']['note'])
        st.markdown(f"**THE Medical & Health:** {result['rankings']['the_medical']['display']}")
        st.caption(result['rankings']['the_medical']['note'])

    st.subheader("PubMed / research footprint")
    st.write(result["pubmed_summary"])

    st.subheader("Source links")
    links = build_source_links(school_name, result["matched_entity"])
    for label, url in links.items():
        st.markdown(f"- [{label}]({url})")

    st.subheader("Scoring notes")
    for note in result["notes"]:
        st.write(f"- {note}")

with st.sidebar:
    st.header("Scoring model used in this MVP")
    st.markdown(
        """
        **Overall academic-strength score (0–100)**

        - External rankings signal: **60%**
          - QS Medicine: 25% of rankings block
          - THE Medical & Health: 25% of rankings block
          - U.S. News Clinical Medicine: 30% of rankings block
          - U.S. News Best Global overall: 20% of rankings block
        - Research footprint signal (PubMed): **20%**
        - Name/parent-university match quality: **10%**
        - Data completeness signal: **10%**

        **Confidence score** reflects ranking coverage, match certainty, and whether multiple sources agree.
        """
    )

    st.header("Examples to try")
    st.code("University of Hong Kong")
    st.code("American University of Antigua College of Medicine")