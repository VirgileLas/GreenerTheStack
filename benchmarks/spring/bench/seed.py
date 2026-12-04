"""Même jeu que le banc Flask : 200 utilisateurs, 2000 articles, 50 tags (3/article), 0-30 favoris/article,
20 abonnements/utilisateur, 0-15 commentaires/article. user1 (inscrit par l'API) fournit le hash bcrypt."""
import random, sqlite3
random.seed(42)
c = sqlite3.connect('/data/dev.db')
uid1, pw = c.execute("select id, password from users where username='user1'").fetchone()
for t in ('article_tags', 'tags', 'articles', 'article_favorites', 'follows', 'comments'):
    c.execute(f'delete from {t}')
c.execute("delete from users where username != 'user1'")
U = [uid1] + ['u%d' % i for i in range(2, 201)]
c.executemany('insert into users(id, username, password, email, bio, image) values (?,?,?,?,?,?)',
              [(U[i - 1], 'user%d' % i, pw, 'user%d@bench.io' % i, '', '') for i in range(2, 201)])
T0 = 1704067200000  # 2024-01-01, en ms comme DateTimeHandler
c.executemany('insert into tags(id, name) values (?,?)', [('t%d' % i, 'tag%d' % i) for i in range(1, 51)])
c.executemany('insert into articles(id, user_id, slug, title, description, body, created_at, updated_at) values (?,?,?,?,?,?,?,?)',
              [('a%d' % i, random.choice(U), 'article-%d' % i, 'Article %d' % i, 'd', 'lorem ipsum ' * 50,
                T0 + i * 60000, T0 + i * 60000) for i in range(1, 2001)])
c.executemany('insert into article_tags(article_id, tag_id) values (?,?)',
              [('a%d' % a, 't%d' % t) for a in range(1, 2001) for t in random.sample(range(1, 51), 3)])
c.executemany('insert into article_favorites(article_id, user_id) values (?,?)',
              [('a%d' % a, u) for a in range(1, 2001) for u in random.sample(U, random.randint(0, 30))])
c.executemany('insert into follows(user_id, follow_id) values (?,?)',
              [(u, f) for u in U for f in random.sample([x for x in U if x != u], 20)])
c.executemany('insert into comments(id, body, article_id, user_id, created_at, updated_at) values (?,?,?,?,?,?)',
              [('c%d_%d' % (a, k), 'c', 'a%d' % a, random.choice(U), T0 + a * 60000 + k, T0 + a * 60000 + k)
               for a in range(1, 2001) for k in range(random.randint(0, 15))])
c.commit()
print({t: c.execute(f'select count(*) from {t}').fetchone()[0] for t in ('users', 'articles', 'article_favorites', 'follows', 'comments')})
