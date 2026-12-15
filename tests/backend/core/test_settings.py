from config import settings


def test_default_model_profile_is_available():
    assert settings.DEFAULT_PROFILE in settings.MODEL_PROFILES
    assert settings.MODEL_PROFILES[settings.DEFAULT_PROFILE]["name"]
    assert isinstance(settings.MODEL_PROFILES[settings.DEFAULT_PROFILE]["options"], dict)


def test_coding_model_candidates_have_names_and_options():
    assert settings.CODING_MODEL_CANDIDATES
    for profile in settings.CODING_MODEL_CANDIDATES.values():
        assert profile["name"]
        assert isinstance(profile["options"], dict)