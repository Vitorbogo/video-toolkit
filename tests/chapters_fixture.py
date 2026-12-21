"""A long talk with every kind of removal, in three topics (tests/test_chapters.py, and the short-video golden
edit-plan.md in tests/fixtures/edit-plan-short.md). Synthetic words, no recording."""


def phrase(text, t0, dur=0.3, gap=0.1):
    out, t = [], t0
    for w in text.split():
        out.append({"w": w, "start": round(t, 3), "end": round(t + dur, 3)}); t += dur + gap
    return out


def say(*parts):
    """(text, start) pairs -> words, in order."""
    return [w for text, t0 in parts for w in phrase(text, t0)]


TOTAL = 64.0
WORDS = say(
    # topic 1, 0-22.5 s: a filler, a retake (unfinished, restarted), a long silence
    ("Bom dia a todos e bem vindos ao canal.", 0.5),
    ("Hoje vamos falar de contratos ééé de prestação de serviço.", 5.0),
    ("O contrato tem", 10.0),
    ("O contrato tem três cláusulas que importam muito.", 12.0),
    ("Vamos ver cada uma delas com calma agora.", 18.0),
    # topic 2, 22.5-43.5 s: a stutter, a hand cut, a trim over a pause
    ("A primeira cláusula é é o objeto do contrato.", 23.0),
    ("Isso aqui eu não sei se vale a pena dizer.", 27.5),
    ("Ela diz o que vai ser entregue ao cliente.", 32.5),
    ("Sem ela o contrato não vale quase nada.", 37.5),
    # topic 3, 43.5-64 s: a filler, a repeated sentence left for the author (possible retake)
    ("A segunda cláusula fala do prazo de entrega.", 44.0),
    ("O prazo é a data final.", 48.0),
    ("O prazo é a data de entrega combinada.", 51.0),
    ("E a terceira, ééé, fala do pagamento ao final.", 55.0),
    ("Até a próxima e obrigado por assistir.", 59.5),
)
EDIT = {"cut": [[27.4, 31.5, "off topic"]], "trim": [[36.2, 37.2, "breath"]]}
CHAPTERS = [{"at": 0.0, "title": "Abertura"}, {"at": 22.5, "title": "O objeto"}, {"at": 43.5, "title": "Prazo e pagamento"}]
