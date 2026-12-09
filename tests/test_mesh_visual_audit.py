from pathlib import Path


def test_review_has_bottom_and_exposes_visual_limitations():
    html=Path('frontend/mesh-preview.html').read_text(encoding='utf-8')
    assert 'id="bottom"' in html
    assert 'id="visual-audit"' in html
    script=Path('frontend/js/mesh-preview.js').read_text(encoding='utf-8')
    assert 'foundation_interior_yarn_edges' in script
    assert 'seam_min_gap_cm' in script
