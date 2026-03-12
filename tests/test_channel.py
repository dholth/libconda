from libconda.channel import Channel


def test_named_channel():
    channel = Channel.cached("conda-forge")
    assert channel.channel_name == "conda-forge"
    assert channel.channel_location == "conda.anaconda.org"
    assert channel.canonical_name == "conda-forge"
    assert channel.urls() == [
        "https://conda.anaconda.org/conda-forge/linux-64",
        "https://conda.anaconda.org/conda-forge/noarch",
    ]


def test_channel_with_platform():
    channel = Channel.cached("conda-forge/win-64")
    assert channel.subdir == "win-64"
    assert channel.urls() == [
        "https://conda.anaconda.org/conda-forge/win-64",
        "https://conda.anaconda.org/conda-forge/noarch",
    ]


def test_defaults_channel_multichannel():
    channel = Channel.cached("defaults")
    assert channel.canonical_name == "defaults"
    assert channel.urls() == [
        "https://repo.anaconda.com/pkgs/main/linux-64",
        "https://repo.anaconda.com/pkgs/main/noarch",
        "https://repo.anaconda.com/pkgs/r/linux-64",
        "https://repo.anaconda.com/pkgs/r/noarch",
    ]


def test_url_channel():
    channel = Channel.cached("https://repo.anaconda.com/pkgs/main/osx-64")
    assert channel.name == "pkgs/main"
    assert channel.subdir == "osx-64"
    assert channel.canonical_name == "defaults"
