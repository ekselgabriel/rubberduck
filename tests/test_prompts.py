"""Tests for tone presets — the soul of rubberduck."""

import pytest

from rubberduck.prompts import TONES, get_tone


class TestToneLookup:
    """get_tone returns the right preset or falls back to stoic."""

    def test_all_three_tones_exist(self):
        assert "stoic" in TONES
        assert "socratic" in TONES
        assert "curious" in TONES

    def test_get_stoic(self):
        tone = get_tone("stoic")
        assert tone["name"] == "Stoic"
        assert "system" in tone
        assert "greeting" in tone
        assert "farewell" in tone

    def test_get_socratic(self):
        tone = get_tone("socratic")
        assert tone["name"] == "Socratic"

    def test_get_curious(self):
        tone = get_tone("curious")
        assert tone["name"] == "Curious"

    def test_unknown_tone_falls_back_to_stoic(self):
        tone = get_tone("nonexistent")
        assert tone["name"] == "Stoic"

    def test_empty_string_falls_back_to_stoic(self):
        tone = get_tone("")
        assert tone["name"] == "Stoic"

    def test_tone_lookup_is_case_insensitive(self):
        assert get_tone("Stoic")["name"] == "Stoic"
        assert get_tone("CURIOUS")["name"] == "Curious"
        assert get_tone(" socratic ")["name"] == "Socratic"

    @pytest.mark.parametrize("name", ["stoic", "socratic", "curious"])
    def test_every_tone_has_required_fields(self, name):
        tone = get_tone(name)
        assert "system" in tone and len(tone["system"]) > 50
        assert "greeting" in tone and isinstance(tone["greeting"], str)
        assert "farewell" in tone and isinstance(tone["farewell"], str)


class TestSystemPromptContract:
    """The system prompt is the whole product — it must enforce the core rule."""

    @pytest.mark.parametrize("name", ["stoic", "socratic", "curious"])
    def test_prompt_forbids_answering(self, name):
        """Every tone must explicitly state it NEVER answers."""
        system = get_tone(name)["system"].lower()
        assert "never answer" in system or "never give" in system or "refuses" in system

    @pytest.mark.parametrize("name", ["stoic", "socratic", "curious"])
    def test_prompt_enforces_questions_only(self, name):
        """Every tone must explicitly require asking questions."""
        system = get_tone(name)["system"].lower()
        assert "ask" in system and "question" in system

    @pytest.mark.parametrize("name", ["stoic", "socratic", "curious"])
    def test_prompt_has_redirection_rule(self, name):
        """Every tone must tell the model to redirect user questions back."""
        system = get_tone(name)["system"].lower()
        assert "redirect" in system or "won't answer" in system or "don't answer" in system or "i don't answer" in system or "not telling" in system

    @pytest.mark.parametrize("name", ["stoic", "socratic", "curious"])
    def test_prompt_enforces_no_code(self, name):
        """Every tone must forbid writing code."""
        system = get_tone(name)["system"].lower()
        assert "never write code" in system or "never give advice" in system
