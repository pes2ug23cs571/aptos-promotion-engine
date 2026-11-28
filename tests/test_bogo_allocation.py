from app.pricing import price
from app.pricing_v2 import price as old_price


def test_free_cap_allocation_and_old_optimizer():
    cart = [{'sku':'shirt','price':2000,'quantity':2}, {'sku':'cap','price':1000,'quantity':1}]
    rules = [{'id':'bogo','type':'bogo','buy_sku':'shirt','get_sku':'cap','x':2,'y':1}]
    result = price(cart,rules)
    assert result['final_total'] == 4000
    assert [line['paid'] for line in result['lines']] == [4000,0]
    assert old_price(cart,rules)['lines'][1]['paid'] == 800


def test_same_category_cheapest_free():
    cart = [{'sku':'a','price':200,'quantity':1}, {'sku':'b','price':100,'quantity':1}]
    rules = [{'id':'bogo','type':'bogo','x':1,'y':1}]
    assert [line['paid'] for line in price(cart,rules)['lines']] == [200,0]
