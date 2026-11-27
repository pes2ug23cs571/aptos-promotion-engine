from app.pricing import price
from app.pricing_legacy import price as legacy_price


def test_cheapest_available_after_competing_offer():
    cart = [{'sku':'shirt','price':2000,'quantity':2},
            {'sku':'cap','category':'sale','price':500,'quantity':1},
            {'sku':'cap','price':1500,'quantity':1}]
    rules = [{'id':'bogo','type':'bogo','buy_sku':'shirt','get_sku':'cap','x':2,'y':1},
             {'id':'sale','type':'fixed','category':'sale','amount':500}]
    assert legacy_price(cart,rules)['final_total'] == 5500
    result = price(cart,rules)
    assert result['final_total'] == 4000
    assert result == price(cart,list(reversed(rules)))
    assert sum(l['paid'] for l in result['lines']) == 4000


def test_stacking_order_changes_optimum():
    cart = [{'sku':'a','price':100,'quantity':1}, {'sku':'b','price':100,'quantity':1}]
    rules = [{'id':'a','type':'threshold','threshold':0,'amount':110,'stackable':True},
             {'id':'b','type':'fixed','sku':'a','amount':100}]
    assert legacy_price(cart,rules)['final_total'] == 45
    result = price(cart,rules)
    assert result['final_total'] == 0
    assert result['trace']['applied'][0]['rule'] == 'b'
    assert result == price(cart,list(reversed(rules)))
