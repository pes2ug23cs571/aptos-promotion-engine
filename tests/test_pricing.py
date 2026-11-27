import pytest
from app.pricing import price,allocate
from harness.generate_data import cases
from harness.invariant_checker import check
@pytest.mark.parametrize('case',cases())
def test_golden(case):
    result=price(case['cart'],case['rules']); check(result); assert result['final_total']==case['expected']
def test_spread(): assert allocate(1000,[1000]*3)==[333,333,334]
def test_bundle():
    assert price([{'sku':'a','price':500,'quantity':2}],[{'id':'b','type':'bundle','items':['a','a'],'bundle_price':700}])['final_total']==700
@pytest.mark.parametrize('kind,extra',[('threshold',{'threshold':1000}),('nth_visit',{'nth':5}),('once_30_days',{})])
def test_order(kind,extra):
    assert price([{'sku':'a','price':1000,'quantity':1}],[{'id':'r','type':kind,'amount':100,**extra}],visits=5)['final_total']==900
