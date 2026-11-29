from helpers_v5 import test_account as account

def test_setup_status_independent_and_saved():
    c,_,_=account(); other,_,_=account()
    assert c.get('/api/v23/setup-status').json()=={'pricingConfigured':False,'alertsConfigured':False}
    assert c.put('/api/v23/quote-rules',json={'tariff':.9,'moduleWatts':620,'projectionYears':25}).status_code==200
    assert c.get('/api/v23/setup-status').json()=={'pricingConfigured':True,'alertsConfigured':False}
    assert c.put('/api/v23/preferences',json={'yellow':2,'red':5}).status_code==200
    assert c.get('/api/v23/setup-status').json()=={'pricingConfigured':True,'alertsConfigured':True}
    assert other.get('/api/v23/setup-status').json()=={'pricingConfigured':False,'alertsConfigured':False}
    assert c.get('/api/v23/quote-rules').json()['moduleWatts']==620
    assert c.put('/api/v23/quote-rules',json={'moduleWatts':0}).status_code==422
