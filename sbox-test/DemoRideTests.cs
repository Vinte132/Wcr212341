namespace NetSim;

/// <summary>
/// Pretend players call the same ride over a pretend connection, using the engine's real networking.
/// </summary>
[TestClass]
public class DemoRideTests
{
	[TestInitialize]
	public void Init() => ThreadSafe.MarkMainThread();

	static DemoRide Ride( NetSimulation sim, SimPeer peer, Guid id ) =>
		sim.As( peer, () => Game.ActiveScene.Directory.FindByGuid( id ).Components.Get<DemoRide>() );

	static void Call( NetSimulation sim, SimPeer peer, Guid id ) => sim.As( peer, () => Ride( sim, peer, id ).Call() );

	static Guid GoingTo( NetSimulation sim, SimPeer peer, Guid id ) => sim.As( peer, () => Ride( sim, peer, id ).GoingTo );

	static (NetSimulation Sim, SimPeer Owner, SimPeer Guest, Guid Id) Start( float delay, float loss, bool ownerFirst = true, int seed = 1 )
	{
		var sim = new NetSimulation( new NetSimSettings { Seed = seed, Link = new SimLinkSettings { LatencySeconds = delay, Loss = loss } } );
		var owner = sim.Join();
		var guest = sim.Join();

		var id = sim.As( sim.Host, () =>
		{
			var go = new GameObject( true, "ride" );
			var ride = go.Components.Create<DemoRide>();
			ride.BelongsTo = owner.Local.Id;
			ride.OwnerFirst = ownerFirst;
			go.NetworkSpawn( null );
			return go.Id;
		} );

		sim.RunSeconds( 2 );
		return (sim, owner, guest, id);
	}

	static void AssertEveryoneSees( NetSimulation sim, Guid id, Guid expected, string message )
	{
		foreach ( var peer in sim.Peers )
			Assert.AreEqual( expected, GoingTo( sim, peer, id ), $"{message} ({peer} disagrees)" );
	}

	[TestMethod]
	[DataRow( 0.02f, 0f, true, DisplayName = "Both call, good connection, owner sent first" )]
	[DataRow( 0.02f, 0f, false, DisplayName = "Both call, good connection, guest sent first" )]
	[DataRow( 0.15f, 0.1f, true, DisplayName = "Both call, bad connection, owner sent first" )]
	[DataRow( 0.15f, 0.1f, false, DisplayName = "Both call, bad connection, guest sent first" )]
	public void OwnerGetsTheRideWhenBothCallAtOnce( float delay, float loss, bool ownerSentFirst )
	{
		var (sim, owner, guest, id) = Start( delay, loss );
		using var _ = sim;

		Call( sim, ownerSentFirst ? owner : guest, id );
		Call( sim, ownerSentFirst ? guest : owner, id );
		sim.RunSeconds( 3 );

		AssertEveryoneSees( sim, id, owner.Local.Id, "the owner should have the ride" );
	}

	/// <summary>
	/// The same moment without the owner-first rule. The guest must win, which proves the test above can fail.
	/// </summary>
	[TestMethod]
	public void WithoutTheRuleTheGuestTakesIt()
	{
		var (sim, _, guest, id) = Start( 0.05f, 0, ownerFirst: false );
		using var __ = sim;

		Call( sim, guest, id );
		Call( sim, sim.Clients[0], id );
		sim.RunSeconds( 2 );

		AssertEveryoneSees( sim, id, guest.Local.Id, "first come, first served" );
	}

	[TestMethod]
	public void RideIsFreeAgainWhenItsCallerDisconnects()
	{
		var (sim, owner, guest, id) = Start( 0.05f, 0 );
		using var _ = sim;

		Call( sim, owner, id );
		sim.RunSeconds( 1 );
		AssertEveryoneSees( sim, id, owner.Local.Id, "the owner called it" );

		sim.As( sim.Host, () => sim.Host.System.OnDisconnected( owner.ToHost.Remote ) );
		sim.Clients.Remove( owner );
		sim.RunSeconds( 1 );
		AssertEveryoneSees( sim, id, Guid.Empty, "nobody is waiting for it now" );

		Call( sim, guest, id );
		sim.RunSeconds( 1 );
		AssertEveryoneSees( sim, id, guest.Local.Id, "the guest can call it now" );
	}

	/// <summary>
	/// Six people press the button over and over on random connections. They must all end up agreeing.
	/// </summary>
	[TestMethod]
	public void ManyPeopleSpammingStillAgree()
	{
		for ( var seed = 1; seed <= 20; seed++ )
		{
			var random = new Random( seed );
			var (sim, owner, _, id) = Start( 0.01f + (float)random.NextDouble() * 0.15f, (float)random.NextDouble() * 0.1f, seed: seed );
			using var __ = sim;
			for ( var i = 0; i < 4; i++ ) sim.Join();

			for ( var frame = 0; frame < 180; frame++ )
			{
				foreach ( var peer in sim.Clients )
					if ( random.NextDouble() < 0.05 ) Call( sim, peer, id );
				sim.Step();
			}

			Call( sim, owner, id );
			sim.RunSeconds( 4 );
			AssertEveryoneSees( sim, id, owner.Local.Id, $"seed {seed}: the owner called last" );
		}
	}
}
