from app.pricing import CompiledRules, price, allocate


def test_compiled_trace_parity():
    rules=[{'id':'z','type':'fixed','sku':'missing','amount':5},
           {'id':'a','type':'percentage','sku':'A','percent':20},
           {'id':'b','type':'once_30_days','amount':50}]
    cart=[{'sku':'A','price':100,'quantity':2}]
    compiled=CompiledRules(rules)
    for blocked in ([],['z'],['b']):
        assert price(cart,compiled,7,blocked=blocked)==price(cart,rules,7,blocked=blocked)


def test_single_weight_allocation():
    for amount in range(101):
        assert allocate(amount,[100])==[amount]
