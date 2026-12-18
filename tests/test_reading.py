import json
import re
from pathlib import Path
import pytest
from app import bibliography as bib,language, llm,network,reading
from app.versions import version_pair


def block(i,text,indent=72,kind="reference"):
    return {"id":i,"page":2,"ordinal":i,"kind":kind,"text":text,"heading":"Refs","bbox":json.dumps([indent,10,215,30])}


def test_bracket_markers_expand_numeric_ranges_and_deduplicate():
    assert bib.labels("See [3, 5–7], [3] and [AA+01].")==["3","5","6","7","AA+01"]
    assert not bib.labels("[1-8999]")


def test_hanging_indents_and_initials_do_not_start_an_appendix():
    rows=[block(1,"References",kind="heading"),block(2,"M. Rivera, S. Adams, and L. Kim."),
          block(3,"A useful method for reading, 2019.",83),block(4,"X. Yang and S. Lin."),
          block(5,"Reproducibility for readers. 2021.",83),block(6,"A. Supplemental Experiments"),
          block(7,"More results are shown in Figure 2.")]
    bib.rebuild_sections(rows,{})
    refs=bib.entries_for(rows)
    assert len(refs)==2 and "2019" in refs[0]["text"] and refs[0]["chunk_id"]==2
    assert rows[5]["kind"]=="heading" and rows[6]["kind"]!="reference"


def test_numbered_bibliography_keeps_wrapped_arxiv_ids():
    rows=[block(1,"[11] Authors and title, first line."),block(2,"arXiv:2001.12345, 2020.",83),
          block(3,"[12] Other authors and title, 2021."),block(4,"10")]
    refs=bib.entries_for(rows)
    assert [r["label"] for r in refs]==["11","12"]
    assert "arXiv:2001.12345" in refs[0]["text"] and refs[0]["chunk_id"]==1


def test_no_revision_recommendation_from_time_or_different_ids():
    a={"arxiv_id":"1000.0001v3","id":"x"}
    b={"arxiv_id":"1000.0003v7","id":"y"}
    assert not version_pair(a,b)["newer_id"]
    assert version_pair(a,{**b,"arxiv_id":"1000.0001v12"})["newer_id"]=="y"


def test_translation_preserves_math_code_and_references(monkeypatch):
    value="A formula $x_1^2$ and "+chr(96)+"torch.max(x)"+chr(96)+" in [2, 3], 12 hours."
    calls=[]
    def generate(_,prompt,limit):
        calls.append(prompt)
        return prompt.replace("A formula","公式").replace("hours","小时")
    monkeypatch.setattr(llm,"generate",generate)
    out=language.translate(value)
    assert "$x_1^2$" in out and "torch.max(x)" in out and "[2, 3]" in out
    assert all("torch" not in v and "x_1" not in v for v in calls)
    assert "12 小时" in out
    assert language.copy_only("return torch.max(x)","paragraph")
    assert language.copy_only("The title of a cited work, 2025.","reference")


def test_translation_dropped_numbers_must_be_withdrawn(monkeypatch):
    monkeypatch.setattr(llm,"generate",lambda *a:"被改错的译文")
    with pytest.raises(ValueError):
        language.translate("An experiment with 512 tokens.")


def test_alphanumeric_references():
    refs=bib.entries_for([block(1,"[AAB+21] First Author and Coauthors."),block(2,"Other details of the same work.",88),
                           block(3,"[CD19] Second author. Article title.")])
    assert len(refs)==2 and refs[1]["label"]=="CD19"


def test_scan_rows_are_candidates_only():
    boxes=[]
    for row in range(4):
        for col in range(3):
            boxes.append({"text":str(row+col),"bbox":json.dumps([10+col*80,10+row*24,75+col*80,20+row*24])})
    found=reading.scan_tables(boxes)
    assert found[0]["mode"]=="ocr_rows" and found[0]["row_count"]==4 and found[0]["col_count"]==3


def test_rank_accounts_for_isolated_nodes():
    import networkx as nx
    g=nx.DiGraph()
    g.add_edges_from([("a","c"),("b","c")]);g.add_node("d")
    ranks=network.page_rank(g)
    assert sum(ranks.values())==pytest.approx(1) and ranks["c"]>ranks["a"] and ranks["d"]>0
