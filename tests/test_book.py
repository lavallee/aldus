import json
import zipfile

import pymupdf
import pytest
import yaml

from aldus.cli import main

from .conftest import chart

PDF = "The-Hales-of-Low-Farm"


def edit(path, change):
    data = yaml.safe_load(path.read_text()) or {}
    change(data)
    path.write_text(yaml.safe_dump(data))


def words(path):
    with pymupdf.open(path) as doc:
        return " ".join(" ".join(p.get_text() for p in doc).split())


def test_new_starts_a_book_and_leaves_a_used_folder_alone(tmp_path, capsys):
    folder = tmp_path / "book"
    assert main(["new", str(folder)]) == 0
    assert (folder / "chapters/01-farm.md").is_file()
    assert main(["new", str(folder)]) == 1
    assert "already has files" in capsys.readouterr().err


def test_every_kind_of_block_is_set_and_checked(full):
    found = json.loads((full / "out/checks.json").read_text())
    assert (found["records"], found["maps"], found["passages"]) == (9, 1, 9)
    text = words(full / f"out/{PDF}.pdf")
    assert "They were married." in text and "£55" in text
    assert "Only the electronic edition" not in text


def test_a_second_build_gives_the_same_book(full):
    before = (full / f"out/{PDF}.pdf").read_bytes()
    assert main(["build", str(full)]) == 0
    assert (full / f"out/{PDF}.pdf").read_bytes() == before


def test_the_screen_copy_has_the_same_words_in_a_smaller_file(full):
    assert main(["share", str(full), "--dpi", "110"]) == 0
    printed, screen = full / f"out/{PDF}.pdf", full / f"out/{PDF}-screen.pdf"
    assert words(printed) == words(screen)
    assert screen.stat().st_size < printed.stat().st_size


def test_the_ebook_has_its_own_passages(full):
    assert main(["ebook", str(full)]) == 0
    with zipfile.ZipFile(full / f"out/{PDF}.epub") as z:
        assert z.namelist()[0] == "mimetype"
        text = "".join(z.read(n).decode() for n in z.namelist() if n.endswith(".xhtml"))
    assert "Only the electronic edition has this." in text
    assert "They were married." in text


@pytest.mark.parametrize(
    ("file", "change", "message"),
    [
        ("people.yaml", lambda d: d["ruth"].update(living=True), "ruth is marked as living"),
        ("people.yaml", lambda d: d["ruth"].update(parents=["amos", "nobody"]), "no person nobody"),
        ("people.yaml", lambda d: d["john"].update(parents=["ruth", None]), "their own ancestors"),
        ("people.yaml", lambda d: d["ruth"].update(born=1832), "unknown field: born"),
        ("book.yaml", lambda d: d.pop("title"), "needs title"),
        ("book.yaml", lambda d: d.update(front=9), "front counts"),
    ],
)
def test_a_mistake_is_named(hale, capsys, file, change, message):
    edit(hale / file, change)
    assert main(["build", str(hale)]) == 1
    assert message in capsys.readouterr().err
    assert not list(hale.glob("out/*.pdf"))


@pytest.mark.parametrize(
    ("line", "message"),
    [
        ("[[nobody|A stranger]] came.", "No person nobody"),
        ("@record nothing", "nothing is missing"),
        ("@map nowhere", "No map called nowhere"),
        ("@sidebar Something", "Unknown instruction @sidebar"),
        ("@note words that are not there | A note.", "words that are not there"),
    ],
)
def test_a_mistake_in_a_chapter_is_named(hale, capsys, line, message):
    path = hale / "chapters/01-farm.md"
    path.write_text(path.read_text() + f"\n\n{line}\n")
    assert main(["build", str(hale)]) == 1
    assert message in capsys.readouterr().err


def test_a_map_with_a_loose_font_is_refused(hale, capsys):
    chart(hale / "farm.pdf", "Helvetica")
    (hale / "maps.yaml").write_text("farm: {title: The farm, file: farm.pdf, height: 100}")
    path = hale / "chapters/01-farm.md"
    path.write_text(path.read_text() + "\n\n@map farm\n")
    assert main(["build", str(hale)]) == 1
    assert "Not embedded: Helvetica" in capsys.readouterr().err
