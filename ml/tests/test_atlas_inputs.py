"""Atlas inputs: the corpus loaders (ml/atlas/corpora.py) and the version 2 alignment rule
(ml/atlas/align.py), on small synthetic inputs."""
import json

import numpy as np
import pandas as pd
import pytest

from ml.atlas import align, corpora, space


def act_frame(articles=range(1, 9), parts=2):
    rows = [{'corpus': 'ai_act', 'item_id': f'{lang}:art_{a}:{p}', 'language': lang, 'unit': f'art_{a}',
             'group': f'art_{a}'} for lang in ('sv', 'en') for a in articles for p in range(1, parts + 1)]
    rows.append({'corpus': 'ai_act', 'item_id': 'sv:rec_3:1', 'language': 'sv', 'unit': 'rec_3', 'group': 'rec_3'})
    return pd.DataFrame(rows)


def test_article_numbers_and_the_even_odd_halves():
    frame = act_frame()
    assert align._article(frame).tolist()[:2] == [1, 1] and align._article(frame).iloc[-1] == -1
    sv, en = align._pairs(frame.assign(row=np.arange(len(frame))), odd=True)
    assert len(sv) == len(en) == 8
    assert all(frame.item_id[s][3:] == frame.item_id[e][3:] for s, e in zip(sv, en))
    assert all(int(frame.item_id[s].split('_')[1].split(':')[0]) % 2 == 1 for s in sv)


def test_removing_the_language_direction_restores_translation_matches():
    rng = np.random.default_rng(0)
    frame = act_frame(range(1, 41))
    meaning = {k: rng.normal(size=16) for k in frame.item_id.str[3:]}
    shift = np.zeros(16)
    shift[0] = 6.0  # one strong language direction
    vectors = np.stack([meaning[i[3:]] + (shift if lang == 'sv' else 0) for i, lang in zip(frame.item_id, frame.language)])
    aligned = space.normalise(vectors)
    removed = align.remove(aligned, align.language_directions(frame, aligned, 1))
    assert np.allclose(np.linalg.norm(removed, axis=1), 1)
    assert align.translation_odd(frame, removed) == 1.0
    assert align.translation_odd(frame, removed) >= align.translation_odd(frame, aligned)


def test_retention_counts_only_neighbours_from_other_units():
    rng = np.random.default_rng(1)
    groups = np.repeat(['left', 'right'], 40)
    vectors = space.normalise(np.where(groups == 'left', 3, -3)[:, None] * np.eye(4)[0] + rng.normal(0, .3, (80, 4)))
    frame = pd.DataFrame({'corpus': 'debates', 'group': groups, 'unit': np.arange(80) // 4, 'language': 'sv'})
    assert align.retention_accuracy(frame, vectors) == {'debates': 1.0}
    shuffled = frame.assign(group=np.random.default_rng(2).permutation(groups))
    assert align.retention_accuracy(shuffled, vectors)['debates'] < 0.8


def test_choose_stops_when_no_alignment_keeps_the_groups(monkeypatch):
    frame = act_frame()
    monkeypatch.setattr(align, 'retention_accuracy', lambda f, v: {'debates': 1.0})
    monkeypatch.setattr(align, 'candidates', lambda f, v: {'only': v})
    monkeypatch.setattr(align, 'translation_odd', lambda f, v: 0.5)
    monkeypatch.setattr(space, 'purity', lambda f, v: {'overall': 0.3})
    monkeypatch.setattr(space, 'centre', lambda f, v: v)
    monkeypatch.setattr(align, 'language_gap', lambda f, v: {'gap': 0.0})
    chosen, _, report = align.choose(frame, np.eye(len(frame)))
    assert chosen == 'only' and report['candidates']['only']['eligible']
    calls = []
    # Raw vectors keep every group; the only candidate keeps half of them, under the 0.90 floor.
    monkeypatch.setattr(align, 'retention_accuracy',
                        lambda f, v: calls.append(1) or {'debates': 1.0 if len(calls) == 1 else 0.5})
    with pytest.raises(SystemExit, match='version 2 rule'):
        align.choose(frame, np.eye(len(frame)))


def test_ai_act_is_split_at_numbered_paragraphs(tmp_path, monkeypatch):
    (tmp_path / 'ai-act').mkdir()
    long = 'x' * 70
    for lang in ('sv', 'en'):
        (tmp_path / f'ai-act/article-text-{lang}.json').write_text(json.dumps(
            {'art_5': f'1. {long}\n2. {long}\n3. short', 'art_6': long}), encoding='utf-8')
    monkeypatch.setattr(corpora, 'PUBLIC', tmp_path)
    frame, version = corpora.ai_act()
    assert version == 'atlas-ai-act-v1'
    assert sorted(frame[frame.language == 'sv'].item_id) == ['sv:art_5:1', 'sv:art_5:2', 'sv:art_6:1']
    assert frame.text_hash.str.len().eq(64).all()


def test_jobs_drop_duplicates_and_cut_the_text(tmp_path, monkeypatch):
    ads = [{'id': '1', 'headline': 'Svetsare', 'description': 'ord ' * 200, 'occupation': 'Svetsare',
            'organisation_number': '556', 'published': '2026-11-01'},
           {'id': '2', 'headline': 'Kopia', 'description': 'x', 'duplicate_of': '1', 'published': '2026-11-02'},
           {'id': '3', 'headline': None, 'description': 'kort', 'published': None}]
    (tmp_path / 'ads.json').write_text(json.dumps(ads), encoding='utf-8')
    monkeypatch.setattr(corpora, 'ADS', tmp_path / 'ads.json')
    frame, _ = corpora.jobs()
    assert frame.item_id.tolist() == ['1', '3']
    assert len(frame.text[0].split()) == corpora.AD_WORDS
    assert frame.unit.tolist() == ['556', '3'] and frame.group[1] == 'unknown' and frame.year[1] == 0


def test_load_all_deduplicates_and_keeps_row_order(monkeypatch):
    def fake(corpus):
        return lambda: (pd.DataFrame({'corpus': corpus, 'item_id': ['a', 'b', 'c'], 'unit': 'u', 'group': 'g',
                                      'label': 'l', 'year': None, 'language': 'sv', 'text': ['t1', 't1', 't2'],
                                      'text_hash': [f'{corpus}1', f'{corpus}1', f'{corpus}2']}), 'v')
    monkeypatch.setattr(corpora, 'LOADERS', {'one': fake('one'), 'two': fake('two')})
    calls = []

    def embed(texts, hashes, model, revision, version, batch):
        calls.append((model, revision))
        return np.arange(len(texts) * 2, dtype=float).reshape(-1, 2)

    monkeypatch.setattr(corpora.embed, 'embed', embed)
    frame, vectors = corpora.load_all(['one', 'two'])
    assert frame.item_id.tolist() == ['a', 'c', 'a', 'c'] and list(frame.columns) == corpora.COLUMNS
    assert vectors.shape == (4, 2) and vectors.dtype == np.float32
    assert calls == [(corpora.MODEL, corpora.REVISION)] * 2
