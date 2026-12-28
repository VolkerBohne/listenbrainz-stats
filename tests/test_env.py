from listenbrainz_stats.env import load_dotenv, merge_dotenv, parse_dotenv


def test_parse_dotenv_handles_comments_quotes_and_export():
    text = """
    # a comment
    LISTENBRAINZ_USERNAME=rj
    export LISTENBRAINZ_TOKEN="abc123"
    EMPTY=
    SPACED = value with spaces
    SINGLE='quoted value'
    INLINE=value # trailing comment
    HASH='value # kept'
    NOVALUE
    """

    values = parse_dotenv(text)

    assert values == {
        "LISTENBRAINZ_USERNAME": "rj",
        "LISTENBRAINZ_TOKEN": "abc123",
        "EMPTY": "",
        "SPACED": "value with spaces",
        "SINGLE": "quoted value",
        "INLINE": "value",
        "HASH": "value # kept",
    }


def test_load_dotenv_missing_file_returns_empty_mapping(tmp_path):
    assert load_dotenv(tmp_path / "missing.env") == {}


def test_load_dotenv_reads_file(tmp_path):
    env_file = tmp_path / ".env"
    env_file.write_text("LISTENBRAINZ_USERNAME=rj\nLISTENBRAINZ_TOKEN=secret\n")

    assert load_dotenv(env_file) == {
        "LISTENBRAINZ_USERNAME": "rj",
        "LISTENBRAINZ_TOKEN": "secret",
    }


def test_merge_dotenv_keeps_existing_environment_values(tmp_path):
    env_file = tmp_path / ".env"
    env_file.write_text("LISTENBRAINZ_USERNAME=file\nLISTENBRAINZ_TOKEN=file\n")

    merged = merge_dotenv(
        {"LISTENBRAINZ_TOKEN": "environment"},
        env_file,
    )

    assert merged == {
        "LISTENBRAINZ_USERNAME": "file",
        "LISTENBRAINZ_TOKEN": "environment",
    }
