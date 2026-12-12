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

@pytest.mark.parametrize('profile_value,sculpt_value,stations,expected', [
    (None, None, False, True),  # legacy absent fields: auto sculpt joined
    (True, None, False, True),
    (False, None, False, False),
    (True, False, False, False),
    (False, True, False, True),
    (True, False, True, False),
    (False, True, True, True),
    (False, None, True, False),
])
def test_freeform_join_priority(profile_value, sculpt_value, stations, expected):
    from backend.app.schemas.dsl import PartPattern
    profile = {'shape': 'freeform_sculpt', 'target_height_cm': 4, 'max_diameter_cm': 3}
    if profile_value is not None:
        profile['joined_rounds'] = profile_value
    if stations or sculpt_value is not None:
        sculpt = {}
        if sculpt_value is not None:
            sculpt['use_joined_rounds'] = sculpt_value
        if stations:
            sculpt['stations'] = [{'round_index': 1, 'target_stitches': 6},
                                  {'round_index': 10, 'target_stitches': 12}]
        profile['freeform_sculpt'] = sculpt
    part = PartPattern.model_validate({'part_id': 'body', 'name': 'body', 'category': 'body', 'profile': profile})
    result = generate_part_rounds(part, GaugeConfig())
    assert result.profile.joined_rounds is expected
    assert all(row.stitches_in_consumed == prev.stitches_out
               for prev, row in zip(result.rounds, result.rounds[1:]) if not row.is_row)


def test_legacy_freeform_read_does_not_change_existing_profile_or_rounds():
    from backend.app.schemas.dsl import PartPattern
    payload = {'part_id': 'body', 'name': 'body', 'category': 'body',
               'profile': {'shape': 'freeform_sculpt', 'target_height_cm': 4, 'max_diameter_cm': 3},
               'rounds': [{'round_num': 1, 'stitches_out': 6, 'stitches_in_consumed': 0}]}
    loaded = PartPattern.model_validate(payload)
    assert loaded.profile.joined_rounds is False
    assert loaded.rounds[0].stitches_out == 6

def test_live_freeform_inherits_spiral_across_storage():
    from unittest.mock import AsyncMock
    from backend.app.schemas.dsl import DesignBrief, PartPattern
    adapter = LLMAdapter(mode='live')
    adapter._call_live_json = AsyncMock(return_value={'parts': [{
        'part_id': 'body', 'name': 'body', 'category': 'body',
        'profile': {'shape': 'freeform_sculpt', 'target_height_cm': 4,
                    'max_diameter_cm': 3, 'joined_rounds': False,
                    'freeform_sculpt': {'stations': [{'round_index': 1, 'target_stitches': 6},
                                                      {'round_index': 10, 'target_stitches': 12}]}}
    }], 'decisions': []})
    brief = DesignBrief(title='rabbit', raw_description='make a rabbit')
    parts, _ = asyncio.run(adapter.plan_parts_and_decisions(brief, GaugeConfig()))
    reloaded = PartPattern.model_validate_json(parts[0].model_dump_json())
    assert generate_part_rounds(reloaded, GaugeConfig()).profile.joined_rounds is False
