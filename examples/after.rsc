/interface vlan
add interface=bridge name=staff vlan-id=10 mtu=1500
add interface=bridge name=guest vlan-id=20 mtu=1500
/ip route
add dst-address=0.0.0.0/0 gateway=192.0.2.1 distance=2
/ppp secret
add name=demo password="example B"
