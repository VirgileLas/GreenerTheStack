// Seed Mongo du service carts (base « data ») : 5000 paniers, dont c1…c300 avec 8 articles (les « actifs » du scénario),
// les autres avec 0 à 3 articles. Même format que Spring Data (DBRef vers la collection item, champ _class).
// Rejoué avant chaque mesure : docker exec -i bench-sockshop-carts-db-1 mongo --quiet data < seed_carts.js
var _r = db.cart.deleteMany({}); _r = db.item.deleteMany({});
var carts = [], items = [];
for (var i = 1; i <= 5000; i++) {
  var n = i <= 300 ? 8 : i % 4, refs = [];
  for (var j = 0; j < n; j++) {
    var id = new ObjectId(), k = 1 + (i * 7 + j * 131) % 2000;
    items.push({ _id: id, itemId: 'sock-' + ('000' + k).slice(-4), quantity: 1 + j % 3, unitPrice: 5.99 + k % 40, _class: 'works.weave.socks.cart.entities.Item' });
    refs.push(new DBRef('item', id));
  }
  carts.push({ _id: new ObjectId(), customerId: 'c' + i, items: refs, _class: 'works.weave.socks.cart.entities.Cart' });
}
_r = db.item.insertMany(items); _r = db.cart.insertMany(carts);
print(db.cart.count() + ' paniers, ' + db.item.count() + ' articles');
