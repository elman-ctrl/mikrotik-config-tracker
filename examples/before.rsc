# Synthetic branch export
/interface vlan
add interface=bridge name=staff vlan-id=10 mtu=1500
/ip route
add dst-address=0.0.0.0/0 gateway=192.0.2.1 distance=1
/ip pool
add name=old ranges=192.0.2.10-192.0.2.20
/ppp secret
add name=demo password="example A"
