"""Pilot: curated rules, cloze examples, derived flashcards and a generated exercise on top of the extracted preposition chapter."""
import sqlite3, sys, re
db = sqlite3.connect(sys.argv[1]); db.execute("PRAGMA foreign_keys=ON")
q = lambda s, *a: db.execute(s, a)
def pas(seq): return q("select id from passages where seq=?", seq).fetchone()[0]
def concept(slug, name, parent=None):
    q("insert into concepts(parent_id,slug,name) values ((select id from concepts where slug=?),?,?)", parent, slug, name); return q("select id from concepts where slug=?", slug).fetchone()[0]
c_prep = concept("preposition", "La préposition"); c_rep = concept("preposition-repetition", "Répétition de la préposition", "preposition"); c_loc = concept("preposition-particularities", "Particularités de quelques prépositions", "preposition")
for t, c in (("1. Définition", c_prep), ("4. L’emploi des prépositions", c_rep), ("5. La répétition des autres prépositions", c_rep), ("6. Remarques sur quelques prépositions", c_loc)):
    q("insert into topic_concepts select id,? from topics where title=? and start_page_id in (select id from pages where pdf_page between 720 and 739)", c, t)
def rule(concept_id, stmt, expl, rtype, seqs, level="B2"):
    rid = q("insert into rules(concept_id,statement,explanation,rule_type,level,origin,status) values (?,?,?,?,?, 'curated','draft')", concept_id, stmt, expl, rtype, level).lastrowid
    for s in seqs: q("insert into rule_passages values (?,?)", rid, pas(s))
    return rid
r1 = rule(c_rep, "Les prépositions à, de, en se répètent devant chaque complément coordonné.", "Règle générale : « il parle de lui à X, à Y et à Z ».", "usage", [20])
r2 = rule(c_rep, "Exception : à, de, en ne se répètent pas quand les compléments forment une locution (arts et métiers, aller et venir).", None, "exception", [21])
r3 = rule(c_rep, "Exception : à, de, en ne se répètent pas quand les compléments désignent le même être ou le même objet (un collègue et ami).", "Si on répète la préposition, on désigne deux personnes distinctes ou on marque une insistance.", "exception", [22, 23])
r4 = rule(c_rep, "Exception : à, de, en ne se répètent pas quand les compléments désignent un groupe, une idée unique ou des actions simultanées.", None, "exception", [24])
r5 = rule(c_rep, "Les autres prépositions ne se répètent en général pas ; on les répète pour donner du relief à chaque complément.", None, "usage", [25, 26])
r6 = rule(c_loc, "À travers ne se construit jamais avec de ; au travers veut toujours de.", "à travers la forêt / au travers de la forêt", "form", [27], "B2")
for ex in (r2, r3, r4): q("insert into rule_relations values (?,?, 'exception_of')", ex, r1)
q("insert into rule_relations values (?,?, 'contrasts_with')", r6, r6) if False else None
# attach extracted examples to the rule that their passage supports
q("update examples set rule_id=(select rule_id from rule_passages rp where rp.passage_id=examples.passage_id order by rule_id limit 1) where passage_id in (select passage_id from rule_passages)")
# cloze: mask the repeated preposition in the first r1 example
ex = q("select id,text from examples where rule_id=? order by id limit 1", r1).fetchone()
cl = re.sub(r"(, )à (Tomphoo et )à ", r"\1___ \2___ ", ex[1])
q("update examples set cloze_text=?, cloze_answer='à ; à' where id=?", cl, ex[0])
# derived flashcards: one per rule + one per cloze
for rid, st in q("select id,statement from rules"):
    q("insert into flashcards(card_type,front,back,rule_id,origin) values ('rule',?,?,?, 'derived')", "Règle — " + db.execute("select name from concepts c join rules r on r.concept_id=c.id where r.id=?", (rid,)).fetchone()[0] + " ?", st, rid)
for eid, ct, ca, rid in q("select id,cloze_text,cloze_answer,rule_id from examples where cloze_text is not null"):
    q("insert into flashcards(card_type,front,back,rule_id,example_id,origin) values ('cloze',?,?,?,?, 'derived')", ct, ca, rid, eid)
# one generated exercise built on the book's examples
exid = q("insert into exercises(source_id,page_id,topic_id,concept_id,level,exercise_type,instruction,origin) values (1,(select page_id from passages where seq=20),(select topic_id from passages where seq=20),?, 'B2','fill_blank','Complétez avec la préposition qui convient, ou mettez – si elle ne doit pas être répétée.','generated')", c_rep).lastrowid
it = q("insert into exercise_items(exercise_id,seq,label,prompt,answer,explanation,example_id) values (?,1,'1','Il faut que je parle de lui à Mumphoo, ___ Tomphoo et ___ Stimphoo.','à ; à','Les prépositions à, de, en se répètent devant chaque complément.',?)", exid, ex[0]).lastrowid
q("insert into item_rules values (?,?)", it, r1)
q("insert into quizzes(title,concept_id,level) values ('Répétition de la préposition — mini-quiz',?, 'B2')", c_rep); q("insert into quiz_items select 1,?,1", it)
# full-text index
q("insert into search_fts(kind,title,text,ref_id) select 'passage', t.title, p.text, p.id from passages p join topics t on t.id=p.topic_id")
q("insert into search_fts(kind,title,text,ref_id) select 'rule', c.name, r.statement||' '||coalesce(r.explanation,''), r.id from rules r join concepts c on c.id=r.concept_id")
q("update flashcards set front='Exception à la règle : « '||(select p.statement from rule_relations rr join rules p on p.id=rr.to_rule_id where rr.from_rule_id=flashcards.rule_id and rr.relation='exception_of')||' »' where card_type='rule' and rule_id in (select from_rule_id from rule_relations where relation='exception_of')")
db.commit()
