import asyncio
import pytest
from backend.app.engines.llm_adapter import LLMAdapter
from backend.app.engines.stitch_math import generate_part_rounds
from backend.app.engines.exporter import export_cro3d
from backend.app.schemas.dsl import CreateOrderRequest, GaugeConfig, PartProfile, PatternSpec

@pytest.mark.parametrize('description,joined', [('make a rabbit', True), ('make a spiral rabbit', False)])
def test_new_plan_and_export(description, joined):
    adapter = LLMAdapter(mode='mock')
    gauge = GaugeConfig()
    async def plan():
        brief = await adapter.understand_brief(CreateOrderRequest(title='rabbit', raw_description=description))
        parts, _ = await adapter.plan_parts_and_decisions(brief, gauge)
        head = next(p for p in parts if p.part_id == 'head')
        head.profile = await adapter.design_part_contour(head, gauge, [])
        return brief, generate_part_rounds(head, gauge)
    brief, head = asyncio.run(plan())
    assert head.profile.joined_rounds is joined
    for prev, row in zip(head.rounds, head.rounds[1:]):
        assert row.stitches_in_consumed == prev.stitches_out
    doc = export_cro3d(PatternSpec(order_id='test', brief=brief, gauge=gauge, parts=[head]))
    assert doc['parts'][0]['mode'] == ('joined' if joined else 'spiral')

def test_legacy_profile_without_mode_and_explicit_spiral_are_preserved():
    legacy = PartProfile.model_validate({'shape':'sphere', 'target_height_cm': 3, 'max_diameter_cm': 3})
    assert legacy.joined_rounds is False
    explicit = PartProfile.model_validate({**legacy.model_dump(), 'joined_rounds': False})
    assert explicit.joined_rounds is False

def test_live_plan_respects_explicit_false_and_defaults_missing():
    from unittest.mock import AsyncMock
    from backend.app.schemas.dsl import DesignBrief
    adapter = LLMAdapter(mode='live')
    adapter._call_live_json = AsyncMock(return_value={'parts': [
        {'part_id': 'a', 'name': 'a', 'category': 'head', 'profile': {'shape': 'sphere', 'target_height_cm': 3, 'max_diameter_cm': 3}},
        {'part_id': 'b', 'name': 'b', 'category': 'head', 'profile': {'shape': 'sphere', 'target_height_cm': 3, 'max_diameter_cm': 3, 'joined_rounds': False}},
    ], 'decisions': []})
    brief = DesignBrief(title='rabbit', raw_description='make a rabbit')
    parts, _ = asyncio.run(adapter.plan_parts_and_decisions(brief, GaugeConfig()))
    assert [p.profile.joined_rounds for p in parts] == [True, False]
