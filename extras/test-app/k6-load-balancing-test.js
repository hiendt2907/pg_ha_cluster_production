import { check } from 'k6';
import sql from 'k6/x/sql';

// Test configuration
export const options = {
  scenarios: {
    // Read-only workload (should load balance across standbys)
    readonly_load: {
      executor: 'constant-vus',
      vus: 10,
      duration: '30s',
      exec: 'testReadOnly',
    },
    // Read-write workload (should go to primary)
    readwrite_load: {
      executor: 'constant-vus',
      vus: 5,
      duration: '30s',
      exec: 'testReadWrite',
    },
  },
  thresholds: {
    checks: ['rate>0.95'],
    'iteration_duration': ['p(95)<500'], // 95% of requests under 500ms
  },
};

// Database connection strings
const PGPOOL_HOST = 'pgpool-1';
const PGPOOL_PORT = '5432';
const DB_NAME = 'postgres';

const READONLY_USER = 'app_readonly';
const READONLY_PASSWORD = 'ChangeMeToSecurePassword012';

const READWRITE_USER = 'app_readwrite';
const READWRITE_PASSWORD = 'ChangeMeToSecurePassword789';

// Track which backends handle requests
let readBackends = {};
let writeBackends = {};

export function setup() {
  console.log('🚀 Starting PgPool Load Balancing Test...');
  console.log(`📍 Target: ${PGPOOL_HOST}:${PGPOOL_PORT}`);
  console.log('');
}

export function testReadOnly() {
  const connString = `postgres://${READONLY_USER}:${READONLY_PASSWORD}@${PGPOOL_HOST}:${PGPOOL_PORT}/${DB_NAME}?sslmode=disable`;
  
  const db = sql.open('postgres', connString);
  
  try {
    // Query to get current backend IP
    const results = sql.query(db, `
      SELECT 
        inet_server_addr() as backend_ip,
        current_user,
        pg_is_in_recovery() as is_standby
    `);
    
    check(results, {
      'readonly query succeeded': (r) => r.length > 0,
      'connected as readonly user': (r) => r[0].current_user === 'app_readonly',
      'routed to standby': (r) => r[0].is_standby === true,
    });
    
    if (results.length > 0) {
      const backend = results[0].backend_ip;
      readBackends[backend] = (readBackends[backend] || 0) + 1;
    }
    
  } finally {
    db.close();
  }
}

export function testReadWrite() {
  const connString = `postgres://${READWRITE_USER}:${READWRITE_PASSWORD}@${PGPOOL_HOST}:${PGPOOL_PORT}/${DB_NAME}?sslmode=disable`;
  
  const db = sql.open('postgres', connString);
  
  try {
    // Start transaction
    sql.query(db, 'BEGIN');
    
    // Write operation - should go to primary
    const testValue = Math.floor(Math.random() * 1000000);
    sql.query(db, `
      CREATE TEMP TABLE IF NOT EXISTS k6_test (
        id SERIAL PRIMARY KEY,
        test_value INT,
        created_at TIMESTAMP DEFAULT NOW()
      )
    `);
    
    sql.query(db, `INSERT INTO k6_test (test_value) VALUES (${testValue})`);
    
    // Read back and check backend
    const results = sql.query(db, `
      SELECT 
        inet_server_addr() as backend_ip,
        current_user,
        pg_is_in_recovery() as is_standby,
        test_value
      FROM k6_test WHERE test_value = ${testValue}
    `);
    
    check(results, {
      'write query succeeded': (r) => r.length > 0,
      'connected as readwrite user': (r) => r[0].current_user === 'app_readwrite',
      'routed to primary': (r) => r[0].is_standby === false,
      'data written correctly': (r) => r[0].test_value === testValue,
    });
    
    if (results.length > 0) {
      const backend = results[0].backend_ip;
      writeBackends[backend] = (writeBackends[backend] || 0) + 1;
    }
    
    sql.query(db, 'ROLLBACK');
    
  } finally {
    db.close();
  }
}

export function teardown(data) {
  console.log('');
  console.log('📊 Load Balancing Results:');
  console.log('');
  
  console.log('🔵 READ QUERIES (app_readonly):');
  const totalReads = Object.values(readBackends).reduce((a, b) => a + b, 0);
  Object.entries(readBackends).forEach(([ip, count]) => {
    const percentage = ((count / totalReads) * 100).toFixed(2);
    console.log(`   ${ip}: ${count} requests (${percentage}%)`);
  });
  
  console.log('');
  console.log('🟢 WRITE QUERIES (app_readwrite):');
  const totalWrites = Object.values(writeBackends).reduce((a, b) => a + b, 0);
  Object.entries(writeBackends).forEach(([ip, count]) => {
    const percentage = ((count / totalWrites) * 100).toFixed(2);
    console.log(`   ${ip}: ${count} requests (${percentage}%)`);
  });
  
  console.log('');
  console.log('✅ Test Complete!');
  console.log('');
  console.log('Expected behavior:');
  console.log('  - READ queries should be distributed across multiple standbys');
  console.log('  - WRITE queries should all go to single primary (100%)');
}
