"""
Test database load balancing configuration
"""
import asyncio
from app.database import get_db_read, get_db_write, read_engines
from sqlalchemy import text


async def test_write_connection():
    """Test write connection to pgpool-1"""
    print("\n=== Testing WRITE Connection ===")
    async for session in get_db_write():
        result = await session.execute(text("SELECT inet_server_addr(), inet_server_port(), pg_is_in_recovery()"))
        row = result.fetchone()
        print(f"Connected to: {row[0]}:{row[1]}")
        print(f"Is Recovery (Standby): {row[2]}")
        print(f"Expected: pg-1 (PRIMARY), Recovery=False")


async def test_read_connections():
    """Test read connections to pgpool-1 and pgpool-2"""
    print("\n=== Testing READ Connections (10 requests) ===")
    print(f"Available read engines: {len(read_engines)}")
    
    connections = []
    for i in range(10):
        async for session in get_db_read():
            result = await session.execute(text("SELECT inet_server_addr(), inet_server_port(), pg_is_in_recovery()"))
            row = result.fetchone()
            connections.append({
                'request': i + 1,
                'host': str(row[0]),
                'port': row[1],
                'is_standby': row[2]
            })
            print(f"Request #{i+1}: {row[0]}:{row[1]} (Standby={row[2]})")
    
    # Analyze distribution
    print("\n=== Connection Distribution ===")
    from collections import Counter
    host_counter = Counter(c['host'] for c in connections)
    for host, count in host_counter.items():
        print(f"{host}: {count} requests ({count*10}%)")
    
    standby_count = sum(1 for c in connections if c['is_standby'])
    print(f"\nStandby connections: {standby_count}/10 ({standby_count*10}%)")
    print(f"Expected: All reads should hit STANDBY nodes (pg-2, pg-3, pg-4)")


async def test_load_balancing():
    """Test full load balancing"""
    print("\n" + "="*60)
    print("LOYALTY API - DATABASE LOAD BALANCING TEST")
    print("="*60)
    
    await test_write_connection()
    await test_read_connections()
    
    print("\n" + "="*60)
    print("Test completed!")
    print("="*60)


if __name__ == "__main__":
    asyncio.run(test_load_balancing())
