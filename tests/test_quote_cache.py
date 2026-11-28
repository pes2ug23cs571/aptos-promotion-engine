import json
from app.pricing import CompiledRules, price
from app.quote_cache import encode_quote, _encoded


def test_cached_payload_matches_optimizer_and_reuses_result():
    _encoded.cache_clear()
    cart = [{'sku':'a','price':1000,'quantity':2}]
    rules = CompiledRules([{'id':'x','type':'once_30_days','amount':100}])
    for _ in range(2):
        assert json.loads(encode_quote(cart,rules,7,1,[])) == price(cart,rules,7,1,[])
    assert _encoded.cache_info().hits == 1


def test_cache_separates_all_pricing_inputs():
    cart = [{'sku':'a','price':1000,'quantity':1}]
    rules = CompiledRules([{'id':'x','type':'once_30_days','amount':100}, {'id':'n','type':'nth_visit','nth':2,'amount':200}])
    for version in (7,8):
        for visits in (1,2):
            for blocked in ([],['x']):
                assert json.loads(encode_quote(cart,rules,version,visits,blocked)) == price(cart,rules,version,visits,blocked)
    changed = CompiledRules([{'id':'x','type':'once_30_days','amount':300}])
    assert json.loads(encode_quote(cart,changed,7,1,[])) == price(cart,changed,7,1,[])
    cart[0]['price']=2000
    assert json.loads(encode_quote(cart,rules,7,1,[])) == price(cart,rules,7,1,[])


def test_fast_cache_lookup_and_visit_metadata():
    from app.quote_cache import quote_key
    cart = [{'sku':'a','price':1000,'quantity':1}]
    rules = CompiledRules([{'id':'x','type':'fixed','amount':100}])
    assert not rules.needs_visits
    assert CompiledRules([{'id':'n','type':'nth_visit','nth':2,'amount':100}]).needs_visits
    assert price(cart,rules,1,0,[]) == price(cart,rules,1,9,[])
    _encoded.cache_clear()
    key = quote_key(cart,rules,1,0,[])
    assert _encoded.peek(key) is None
    expected = encode_quote(cart,rules,1,0,[])
    assert _encoded.peek(key) == expected
    assert _encoded.peek(quote_key(cart,rules,1,0,['x'])) is None


def test_cache_miss_reuses_compiled_rules(monkeypatch):
    import app.quote_cache as cache
    rules = CompiledRules([{'id':'x','type':'fixed','amount':100}])
    cart = [{'sku':'a','price':1000,'quantity':1}]
    original = cache.price
    def checked(cart, supplied, version, visits, blocked):
        assert supplied is rules
        return original(cart, supplied, version, visits, blocked)
    monkeypatch.setattr(cache, 'price', checked)
    _encoded.cache_clear()
    assert json.loads(encode_quote(cart,rules,1,0,[])) == price(cart,rules,1,0,[])
