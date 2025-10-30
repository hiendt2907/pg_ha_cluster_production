// Simple load balancing test using pg library
const { Client } = require('pg');

// Track backend distribution
const readBackends = {};
const writeBackends = {};

async function testReadQuery() {
  // Create new connection for each query to test load balancing
  const { Client } = require('pg');
  const client = new Client({
    host: 'pgpool-1',
    port: 5432,
    database: 'postgres',
    user: 'app_readonly',
    password: 'ChangeMeToSecurePassword012',
  });
  
  try {
    await client.connect();
    
    // Simple SELECT query without functions (allows load balancing)
    // Query from pg_catalog (exists on all nodes)
    await client.query('SELECT * FROM pg_class LIMIT 1');
    
    // Now check which backend we're on
    const result = await client.query(`
      SELECT 
        inet_server_addr()::text as backend_ip,
        current_user,
        pg_is_in_recovery() as is_standby
    `);
    
    const { backend_ip, current_user, is_standby } = result.rows[0];
    readBackends[backend_ip] = (readBackends[backend_ip] || 0) + 1;
    
    return { backend_ip, current_user, is_standby };
  } finally {
    await client.end();
  }
}

async function testWriteQuery() {
  // Create new connection for each query
  const { Client } = require('pg');
  const client = new Client({
    host: 'pgpool-1',
    port: 5432,
    database: 'postgres',
    user: 'app_readwrite',
    password: 'ChangeMeToSecurePassword789',
  });
  
  try {
    await client.connect();
    await client.query('BEGIN');
    
    // Create temp table
    await client.query(`
      CREATE TEMP TABLE IF NOT EXISTS load_test (
        id SERIAL PRIMARY KEY,
        test_value INT,
        created_at TIMESTAMP DEFAULT NOW()
      )
    `);
    
    // Insert data
    const testValue = Math.floor(Math.random() * 1000000);
    await client.query('INSERT INTO load_test (test_value) VALUES ($1)', [testValue]);
    
    // Check backend
    const result = await client.query(`
      SELECT 
        inet_server_addr()::text as backend_ip,
        current_user,
        pg_is_in_recovery() as is_standby
    `);
    
    await client.query('ROLLBACK');
    
    const { backend_ip, current_user, is_standby } = result.rows[0];
    writeBackends[backend_ip] = (writeBackends[backend_ip] || 0) + 1;
    
    return { backend_ip, current_user, is_standby };
  } finally {
    await client.end();
  }
}

async function runTest(iterations = 100) {
  console.log('🚀 Starting PgPool Load Balancing Test...');
  console.log(`📍 Target: pgpool-1:5432`);
  console.log(`🔢 Iterations: ${iterations} read queries, ${iterations} write queries`);
  console.log('');
  
  const startTime = Date.now();
  
  // Run read queries
  console.log('🔵 Testing READ queries (app_readonly)...');
  const readPromises = [];
  for (let i = 0; i < iterations; i++) {
    readPromises.push(testReadQuery());
  }
  await Promise.all(readPromises);
  
  // Run write queries
  console.log('🟢 Testing WRITE queries (app_readwrite)...');
  const writePromises = [];
  for (let i = 0; i < iterations; i++) {
    writePromises.push(testWriteQuery());
  }
  await Promise.all(writePromises);
  
  const duration = Date.now() - startTime;
  
  // Print results
  console.log('');
  console.log('📊 Load Balancing Results:');
  console.log('='.repeat(60));
  
  console.log('');
  console.log('🔵 READ QUERIES (app_readonly):');
  const totalReads = Object.values(readBackends).reduce((a, b) => a + b, 0);
  const readEntries = Object.entries(readBackends).sort((a, b) => b[1] - a[1]);
  readEntries.forEach(([ip, count]) => {
    const percentage = ((count / totalReads) * 100).toFixed(2);
    const bar = '█'.repeat(Math.floor(percentage / 2));
    console.log(`   ${ip}: ${count.toString().padStart(4)} requests (${percentage.padStart(6)}%) ${bar}`);
  });
  console.log(`   Total: ${totalReads} requests`);
  
  console.log('');
  console.log('🟢 WRITE QUERIES (app_readwrite):');
  const totalWrites = Object.values(writeBackends).reduce((a, b) => a + b, 0);
  const writeEntries = Object.entries(writeBackends).sort((a, b) => b[1] - a[1]);
  writeEntries.forEach(([ip, count]) => {
    const percentage = ((count / totalWrites) * 100).toFixed(2);
    const bar = '█'.repeat(Math.floor(percentage / 2));
    console.log(`   ${ip}: ${count.toString().padStart(4)} requests (${percentage.padStart(6)}%) ${bar}`);
  });
  console.log(`   Total: ${totalWrites} requests`);
  
  console.log('');
  console.log('⏱️  Performance:');
  console.log(`   Duration: ${duration}ms`);
  console.log(`   Throughput: ${Math.floor((totalReads + totalWrites) / (duration / 1000))} req/sec`);
  console.log(`   Avg latency: ${(duration / (totalReads + totalWrites)).toFixed(2)}ms`);
  
  console.log('');
  console.log('✅ Expected Behavior:');
  console.log('   ✓ READ queries: Distributed across 3 standbys (pg-2, pg-3, pg-4)');
  console.log('   ✓ WRITE queries: All to 1 primary (pg-1) = 100%');
  
  console.log('');
  
  // Verify expectations
  const uniqueReadBackends = Object.keys(readBackends).length;
  const uniqueWriteBackends = Object.keys(writeBackends).length;
  
  if (uniqueReadBackends >= 2) {
    console.log('✅ PASS: Read load balancing working (multiple backends)');
  } else {
    console.log('❌ FAIL: Read queries not balanced (only 1 backend)');
  }
  
  if (uniqueWriteBackends === 1) {
    console.log('✅ PASS: Write routing correct (single primary)');
  } else {
    console.log('❌ FAIL: Write queries going to multiple backends!');
  }
  
  console.log('');
}

// Run test
const iterations = parseInt(process.argv[2]) || 100;

runTest(iterations)
  .then(() => {
    process.exit(0);
  })
  .catch((err) => {
    console.error('❌ Error:', err);
    process.exit(1);
  });
