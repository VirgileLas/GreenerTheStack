"""Jeu de données déterministe : 200 utilisateurs, 2000 articles, 50 tags, favoris, abonnements, commentaires."""
import random, datetime as dt
T = dt.datetime(2024, 1, 1)
from autoapp import app
from conduit.database import db
from conduit.user.models import User
from conduit.profile.models import UserProfile, followers_assoc
from conduit.articles.models import Article, Tags, Comment, favoriter_assoc, tag_assoc

random.seed(42)
with app.app_context():
    # followers_assoc référence userprofile.user_id (non unique) : refusé par Postgres. Bug du dépôt, contourné ici seulement.
    db.engine.execute('DROP TABLE IF EXISTS followers_assoc')
    db.metadata.drop_all(db.engine, tables=[t for t in db.metadata.sorted_tables if t.name != 'followers_assoc'])
    db.metadata.create_all(db.engine, tables=[t for t in db.metadata.sorted_tables if t.name != 'followers_assoc'])
    db.engine.execute('CREATE TABLE followers_assoc (follower INTEGER REFERENCES userprofile(id), followed_by INTEGER REFERENCES userprofile(id))')
    pw = User('x', 'x@x', password='bench').password  # un seul hash bcrypt pour tout le monde
    e = db.engine
    e.execute(User.__table__.insert(), [dict(id=i, username='user%d' % i, email='user%d@bench.io' % i, password=pw,
              created_at=T, updated_at=T) for i in range(1, 201)])
    e.execute(UserProfile.__table__.insert(), [dict(id=i, user_id=i) for i in range(1, 201)])
    e.execute(Tags.__table__.insert(), [dict(id=i, tagname='tag%d' % i) for i in range(1, 51)])
    e.execute(Article.__table__.insert(), [dict(id=i, slug='article-%d' % i, title='Article %d' % i, description='d',
              body='lorem ipsum ' * 50, author_id=random.randint(1, 200), createdAt=T + dt.timedelta(minutes=i), updatedAt=T)
              for i in range(1, 2001)])
    e.execute(tag_assoc.insert(), [dict(article=a, tag=t) for a in range(1, 2001) for t in random.sample(range(1, 51), 3)])
    e.execute(favoriter_assoc.insert(), [dict(favorited_article=a, favoriter=u) for a in range(1, 2001)
              for u in random.sample(range(1, 201), random.randint(0, 30))])
    e.execute(followers_assoc.insert(), [dict(follower=u, followed_by=f) for u in range(1, 201)
              for f in random.sample([x for x in range(1, 201) if x != u], 20)])
    e.execute(Comment.__table__.insert(), [dict(body='c', article_id=a, author_id=random.randint(1, 200),
              createdAt=T, updatedAt=T) for a in range(1, 2001) for _ in range(random.randint(0, 15))])
    for t in ('users', 'userprofile', 'tags', 'article', 'comment'):
        e.execute("SELECT setval(pg_get_serial_sequence('%s','id'), (SELECT max(id) FROM %s))" % (t, t))
    print('seed ok')
