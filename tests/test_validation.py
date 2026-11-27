import pytest
from app.validation import validate_rules
from app.pricing import price


@pytest.mark.parametrize('rule', [
    {'id':'','type':'fixed','amount':1},
    {'id':[],'type':'fixed','amount':1},
    {'id':'A','type':'unknown'},
    {'id':'A','type':'percentage','percent':101},
    {'id':'A','type':'percentage','percent':-1},
    {'id':'A','type':'percentage','percent':True},
    {'id':'A','type':'fixed','amount':-1},
    {'id':'A','type':'fixed'},
    {'id':'A','type':'bogo','x':0,'y':1},
    {'id':'A','type':'bogo','x':1,'y':-1},
    {'id':'A','type':'bundle','items':[],'bundle_price':1},
    {'id':'A','type':'bundle','items':['x'],'bundle_price':-1},
    {'id':'A','type':'threshold','threshold':-1,'amount':1},
    {'id':'A','type':'nth_visit','nth':0,'amount':1},
    {'id':'A','type':'once_30_days','amount':-1},
    {'id':'A','type':'fixed','amount':1,'priority':'high'},
    {'id':'A','type':'fixed','amount':1,'stackable':'false'},
])
def test_invalid_rule(rule):
    with pytest.raises(ValueError):
        validate_rules([rule])


def test_duplicate_ids():
    rule = {'id':'A','type':'fixed','amount':1}
    with pytest.raises(ValueError):
        validate_rules([rule,rule])


def test_valid_rules():
    validate_rules([
        {'id':'A','type':'percentage','percent':100},
        {'id':'B','type':'fixed','amount':0},
        {'id':'C','type':'bogo','x':2,'y':1},
        {'id':'D','type':'bundle','items':['x','x'],'bundle_price':100},
        {'id':'E','type':'threshold','threshold':100,'amount':10},
        {'id':'F','type':'nth_visit','nth':2,'amount':10},
        {'id':'G','type':'once_30_days','amount':10},
    ])
    validate_rules([])


@pytest.mark.parametrize('pa,pb,expected', [(0,1,'B'),(1,0,'A'),(0,0,'A')])
def test_tie_break(pa,pb,expected):
    cart=[{'sku':'x','price':1000,'quantity':1}]
    rules=[{'id':'A','type':'fixed','amount':100,'priority':pa},
           {'id':'B','type':'fixed','amount':100,'priority':pb}]
    assert price(cart,rules)['trace']['applied'][0]['rule']==expected
    assert price(cart,rules)==price(cart,list(reversed(rules)))


def test_exclusivity_across_distinct_units():
    cart=[{'sku':'x','price':1000,'quantity':1},{'sku':'y','price':1000,'quantity':1}]
    rules=[{'id':'A','type':'fixed','sku':'x','amount':100,'group':'g'},
           {'id':'B','type':'fixed','sku':'y','amount':200,'group':'g'}]
    result=price(cart,rules)
    assert result['discount']==200
    assert result['trace']['rejected']==[{'rule':'A','reason':'exclusive_with B'}]


def test_overlapping_bundle_not_greedy():
    cart=[{'sku':s,'price':1000,'quantity':1} for s in 'abcd']
    rules=[{'id':rid,'type':'bundle','items':items,'bundle_price':cost} for rid,items,cost in [('A',['b','c'],1100),('B',['a','b'],1400),('C',['c','d'],1400)]]
    result=price(cart,rules)
    assert result['discount']==1200
    assert {a['rule'] for a in result['trace']['applied']}=={'B','C'}
